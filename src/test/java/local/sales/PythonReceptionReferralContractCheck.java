package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic referral protocol checks; appointment and attachment receipts are not required. */
public final class PythonReceptionReferralContractCheck {
    static final String REFERRAL="internet_hospital_referral";
    static final String DIAGNOSIS="医生说是胃炎";

    static ObjectNode referralResult(ObjectNode binding) {
        ObjectNode valid=result(binding);
        valid.put("sop_id",REFERRAL).put("sop_run_id","referral-run");
        valid.withObject("run_state").put("id","referral-run").put("phase","awaiting");
        valid.withObject("projection").put("phase","awaiting").put("outcome","waiting");
        ObjectNode previous=valid.withObject("previous_sop_run");
        previous.withObject("projection").put("outcome","referral");
        ObjectNode fact=obj("status","answered","value",DIAGNOSIS,"evidence",DIAGNOSIS,"source","current");
        ObjectNode facts=obj("disease_referral",fact);
        previous.withObject("projection").set("sales_facts",facts);
        previous.withObject("projection").set("slots",obj("diagnosis",fact.deepCopy()));
        valid.withObject("projection").set("sales_facts",facts.deepCopy());
        valid.withObject("projection").set("slots",previous.path("projection").path("slots").deepCopy());
        valid.withObject("transition").put("to_sop_id",REFERRAL).put("to_sop_run_id","referral-run")
                .put("reason","disease_referral_confirmed");
        return valid;
    }

    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",null,
                "context",obj("new_customer_message",DIAGNOSIS,"prior_messages",new ObjectNode[0]));
        ObjectNode valid=referralResult(binding);accepts(command,valid);
        for(String source:new String[]{TARGET,FIRST_USE,"first_use_other_medication"}) {
            ObjectNode badCommand=command.deepCopy();badCommand.put("sop_id",source);
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").put("sop_id",source);
            bad.withObject("transition").put("from_sop_id",source);
            rejects(badCommand,bad,"only first consultation may enter referral");
        }
        for(String field:new String[]{"disease_referral","diagnosis"}) {
            for(String property:new String[]{"status","value","evidence"}) {
                ObjectNode bad=valid.deepCopy();
                ObjectNode projection=bad.withObject("previous_sop_run").withObject("projection");
                ObjectNode fact=field.equals("diagnosis")?projection.withObject("slots").withObject(field)
                        :projection.withObject("sales_facts").withObject(field);
                fact.put(property,property.equals("status")?"unknown":"");
                bad.withObject("projection").set("sales_facts",projection.path("sales_facts").deepCopy());
                rejects(command,bad,"referral requires grounded "+field+" "+property);
            }
        }
        ObjectNode badCommand=command.deepCopy();badCommand.withObject("context").put("new_customer_message","好的");
        rejects(badCommand,valid,"customer disease evidence required");
        ObjectNode bad=valid.deepCopy();bad.withObject("transition").put("reason","other");rejects(command,bad,"reason required");
        for(String control:new String[]{"pause","stop"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control",control);
            rejects(command,bad,"referral respects "+control);
        }
        for(String phase:new String[]{"awaiting","active"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase",phase);
            rejects(command,bad,"source native run must complete");
        }
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","complete");
        rejects(command,bad,"referral outcome required");
        bad=valid.deepCopy();bad.put("sop_run_id","first-run");bad.withObject("run_state").put("id","first-run");
        bad.withObject("transition").put("to_sop_run_id","first-run");rejects(command,bad,"independent referral run required");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("changed",true);
        rejects(replyPrepared,bad,"prepared source archive immutable");
        for(String action:new String[]{"prepare","reply","reply_prepared","delivered"}) {
            ObjectNode resume=obj("action",action,"binding",binding,"sop_id",REFERRAL,"sop_version","1","saved",valid,"prepared",prepared);
            accepts(resume,action.equals("prepare")?prepared:valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));
            rejects(resume,bad,"resume retains source archive");
            bad=action.equals("prepare")?prepared.deepCopy():valid.deepCopy();
            bad.put("sop_run_id","replacement-run");bad.withObject("run_state").put("id","replacement-run");
            rejects(resume,bad,"resume retains referral run identity");
        }
        ObjectNode completed=valid.deepCopy();completed.withObject("run_state").put("phase","completed");
        completed.withObject("projection").put("phase","completed").put("outcome","complete");
        completed.put("reply_text","已经帮您约好了，点这个链接进来哈 https://m.xcjk.com/package-studio/pages/doctor/index?doctorId=865&m=&clientId=LSKV0E&safeguardPageReload=1");
        accepts(obj("action","reply","binding",binding,"sop_id",REFERRAL,"sop_version","1","saved",valid),completed);
        System.out.println("PythonReceptionReferralContractCheck passed: grounded disease entry, source identity, early completed intake, independent run, prepare/reply/delivery archive continuity and dialogue-only completion.");
        for(String path:args)validateFixtures(path);
    }

    static void validateFixtures(String path) throws Exception {
        var rows=ConcernAnalysisContext.JSON.readTree(java.nio.file.Files.readString(java.nio.file.Path.of(path)));
        check(rows.isArray()&&!rows.isEmpty(),"native fixture file must contain command/result rows");
        int count=0;
        for(var row:rows) {
            check(row.path("command").isObject()&&row.path("result").isObject(),"native fixture command/result must be objects");
            ObjectNode command=(ObjectNode)row.path("command"),result=(ObjectNode)row.path("result");
            try { new PythonReception(ignored -> result.deepCopy()).run(command); }
            catch(java.io.IOException failure) { throw new java.io.IOException("native fixture row "+count+" action="+command.path("action").asText()+" source="+command.path("sop_id").asText()+" target="+result.path("sop_id").asText()+": "+failure.getMessage(),failure); }
            count++;
        }
        System.out.println("PythonReceptionReferralContractCheck native fixtures passed: "+count+" rows from "+path);
    }
}
