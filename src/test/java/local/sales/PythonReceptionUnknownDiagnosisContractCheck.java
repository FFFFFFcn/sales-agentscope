package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic unknown-diagnosis dialogue protocol; no archive or appointment writes. */
public final class PythonReceptionUnknownDiagnosisContractCheck {
    static final String SOP="consultation_unknown_diagnosis";
    static final String DIAGNOSIS="我不知道是什么病";

    static ObjectNode unknownResult(ObjectNode binding) {
        ObjectNode valid=result(binding);
        valid.put("sop_id",SOP).put("sop_run_id","unknown-diagnosis-run");
        valid.withObject("run_state").put("id","unknown-diagnosis-run").put("phase","awaiting");
        valid.withObject("projection").put("phase","awaiting").put("outcome","offer_referral")
                .put("completion_basis","conversation_only");
        ObjectNode previous=valid.withObject("previous_sop_run");
        previous.withObject("projection").put("outcome","unknown_diagnosis");
        ObjectNode diagnosis=obj("status","unknown","value",DIAGNOSIS,"evidence",DIAGNOSIS,"source","current");
        ObjectNode marker=diagnosis.deepCopy();marker.put("status","answered");
        previous.withObject("projection").set("sales_facts",obj("diagnosis_unknown",marker));
        previous.withObject("projection").set("slots",obj("diagnosis",diagnosis));
        syncInherited(valid);
        valid.withObject("transition").put("to_sop_id",SOP).put("to_sop_run_id","unknown-diagnosis-run")
                .put("reason","diagnosis_unknown_confirmed");
        return valid;
    }

    static void syncInherited(ObjectNode valid) {
        var previous=valid.path("previous_sop_run").path("projection");
        valid.withObject("projection").set("sales_facts",previous.path("sales_facts").deepCopy());
        valid.withObject("projection").set("slots",previous.path("slots").deepCopy());
    }

    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",null,
                "context",obj("new_customer_message",DIAGNOSIS,"prior_messages",new ObjectNode[0]));
        ObjectNode valid=unknownResult(binding);accepts(command,valid);
        ObjectNode normalized=valid.deepCopy();
        normalized.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                .withObject("diagnosis_unknown").put("status","unknown");
        syncInherited(normalized);rejects(command,normalized,"long unknown marker cannot establish self diagnosis");
        ObjectNode shortAnswer=command.deepCopy();shortAnswer.withObject("context").put("new_customer_message","不知道");
        for(String field:new String[]{"diagnosis","diagnosis_unknown"}) {
            ObjectNode projection=normalized.withObject("previous_sop_run").withObject("projection");
            ObjectNode fact=field.equals("diagnosis")?projection.withObject("slots").withObject(field)
                    :projection.withObject("sales_facts").withObject(field);
            fact.put("value","不知道").put("evidence","不知道");
        }
        syncInherited(normalized);rejects(shortAnswer,normalized,"short unknown marker requires delivered diagnosis question");
        normalized.withObject("previous_sop_run").withObject("projection").set("asked",ConcernAnalysisContext.JSON.createArrayNode().add("diagnosis"));
        syncInherited(normalized);accepts(shortAnswer,normalized);
        ObjectNode wrongTarget=normalized.deepCopy();
        wrongTarget.withObject("previous_sop_run").withObject("projection").set("asked",ConcernAnalysisContext.JSON.createArrayNode().add("diagnosis").add("medication"));
        rejects(shortAnswer,wrongTarget,"short unknown marker must answer most recent question");
        for(String source:new String[]{TARGET,FIRST_USE,"first_use_other_medication","internet_hospital_referral"}) {
            ObjectNode badCommand=command.deepCopy();badCommand.put("sop_id",source);
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").put("sop_id",source);
            bad.withObject("transition").put("from_sop_id",source);
            rejects(badCommand,bad,"only first consultation may enter unknown diagnosis");
        }
        for(String field:new String[]{"diagnosis_unknown","diagnosis"}) {
            for(String property:new String[]{"status","value","evidence"}) {
                ObjectNode bad=valid.deepCopy();
                ObjectNode projection=bad.withObject("previous_sop_run").withObject("projection");
                ObjectNode fact=field.equals("diagnosis")?projection.withObject("slots").withObject(field)
                        :projection.withObject("sales_facts").withObject(field);
                fact.put(property,property.equals("status")?"declined":"");syncInherited(bad);
                rejects(command,bad,"unknown diagnosis requires grounded "+field+" "+property);
            }
        }
        ObjectNode bad=valid.deepCopy();
        bad.withObject("previous_sop_run").withObject("projection").withObject("slots").withObject("diagnosis").put("status","answered");
        syncInherited(bad);rejects(command,bad,"diagnosis status must be unknown");
        bad=valid.deepCopy();
        bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("diagnosis_unknown")
                .put("value","不知道").put("evidence","不知道");
        syncInherited(bad);rejects(command,bad,"signal and diagnosis require same complete customer quote");
        ObjectNode badCommand=command.deepCopy();badCommand.withObject("context").put("new_customer_message","好的");
        rejects(badCommand,valid,"customer diagnosis evidence required");
        badCommand.withObject("context").set("prior_messages",ConcernAnalysisContext.JSON.createArrayNode()
                .add(obj("role","assistant","content",DIAGNOSIS)));
        rejects(badCommand,valid,"assistant quote cannot establish customer diagnosis");
        bad=valid.deepCopy();bad.withObject("transition").put("reason","disease_referral_confirmed");rejects(command,bad,"unknown diagnosis reason required");
        for(String control:new String[]{"pause","stop","handoff"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control",control);
            rejects(command,bad,"unknown diagnosis respects "+control);
        }
        for(String phase:new String[]{"awaiting","active"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase",phase);
            rejects(command,bad,"source native run must complete");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("phase",phase);
            rejects(command,bad,"source projection must complete");
        }
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","referral");
        rejects(command,bad,"unknown diagnosis source outcome required");
        bad=valid.deepCopy();bad.put("sop_run_id","first-run");bad.withObject("run_state").put("id","first-run");
        bad.withObject("transition").put("to_sop_run_id","first-run");rejects(command,bad,"independent unknown diagnosis run required");
        bad=valid.deepCopy();bad.withObject("projection").withObject("slots").withObject("diagnosis").put("value","其他诊断");
        rejects(command,bad,"inherited diagnosis must be preserved");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("changed",true);
        rejects(replyPrepared,bad,"prepared source archive immutable");
        for(String action:new String[]{"prepare","reply","reply_prepared","delivered"}) {
            ObjectNode resume=obj("action",action,"binding",binding,"sop_id",SOP,"sop_version","1","saved",valid,"prepared",prepared);
            accepts(resume,action.equals("prepare")?prepared:valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));
            rejects(resume,bad,"resume retains source archive");
            bad=action.equals("prepare")?prepared.deepCopy():valid.deepCopy();
            bad.put("sop_run_id","replacement-run");bad.withObject("run_state").put("id","replacement-run");
            rejects(resume,bad,"resume retains unknown diagnosis run identity");
        }
        ObjectNode completed=valid.deepCopy();completed.withObject("run_state").put("phase","completed");
        completed.withObject("projection").put("phase","completed").put("outcome","complete").put("stage","complete");
        completed.put("reply_text","已经帮您约好了，点这个链接进来哈 https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1");
        accepts(obj("action","reply","binding",binding,"sop_id",SOP,"sop_version","1","saved",valid),completed);
        System.out.println("PythonReceptionUnknownDiagnosisContractCheck passed: unknown diagnosis evidence, source identity, independent run, prepare/reply/delivery continuity and conversation-only completion.");
        for(String path:args)PythonReceptionReferralContractCheck.validateFixtures(path);
    }
}
