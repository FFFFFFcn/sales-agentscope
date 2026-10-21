package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic preventive-care transition and correction protocol; no customer writes. */
public final class PythonReceptionPreventiveCareContractCheck {
    static final String SOP="preventive_care_consultation";
    static final String QUOTE="没有不舒服，只想预防保健";
    static ObjectNode preventiveResult(ObjectNode binding) {
        ObjectNode valid=result(binding);
        valid.put("sop_id",SOP).put("sop_run_id","preventive-run");
        valid.withObject("run_state").put("id","preventive-run").put("phase","awaiting");
        valid.withObject("projection").put("phase","awaiting").put("outcome","waiting");
        ObjectNode projection=valid.withObject("previous_sop_run").withObject("projection");
        projection.put("outcome","preventive_care");
        projection.set("sales_facts",obj("preventive_care_intent",fact("answered","预防保健"),
                "current_discomfort",fact("declined","没有不舒服")));
        projection.set("slots",obj("symptoms",fact("answered","没有不舒服")));
        syncInherited(valid);
        valid.withObject("transition").put("to_sop_id",SOP).put("to_sop_run_id","preventive-run").put("reason","preventive_care_confirmed");
        return valid;
    }
    static ObjectNode fact(String status,String value) {return obj("status",status,"value",value,"evidence",QUOTE,"source","current");}
    static void syncInherited(ObjectNode valid) {PythonReceptionUnknownDiagnosisContractCheck.syncInherited(valid);}
    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",null,
                "context",obj("new_customer_message",QUOTE,"prior_messages",new ObjectNode[0]));
        ObjectNode valid=preventiveResult(binding);accepts(command,valid);
        for(String field:new String[]{"preventive_care_intent","current_discomfort","symptoms"}) {
            for(String property:new String[]{"status","value","evidence"}) {
                ObjectNode bad=valid.deepCopy();
                ObjectNode projection=bad.withObject("previous_sop_run").withObject("projection");
                projection.withObject(field.equals("symptoms")?"slots":"sales_facts").withObject(field)
                        .put(property,property.equals("status")?"unknown":"");
                syncInherited(bad);rejects(command,bad,"requires explicit customer "+field+" "+property);
            }
        }
        ObjectNode mismatched=valid.deepCopy();
        mismatched.withObject("previous_sop_run").withObject("projection").withObject("slots").withObject("symptoms").put("evidence","没有不舒服");
        syncInherited(mismatched);rejects(command,mismatched,"symptoms and no-discomfort quote must match");
        ObjectNode unsafe=valid.deepCopy();
        unsafe.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").set("safety_issue",fact("answered","没有不舒服"));
        syncInherited(unsafe);rejects(command,unsafe,"safety issue blocks preventive entry");
        ObjectNode badCommand=command.deepCopy();badCommand.withObject("context").put("new_customer_message","是的");
        rejects(badCommand,valid,"missing full customer evidence rejected");
        badCommand.withObject("context").set("prior_messages",ConcernAnalysisContext.JSON.createArrayNode().add(obj("role","assistant","content",QUOTE)));
        rejects(badCommand,valid,"assistant evidence rejected");
        badCommand.withObject("context").set("prior_messages",ConcernAnalysisContext.JSON.createArrayNode().add(obj("role","user","content",QUOTE)));
        accepts(badCommand,valid);
        for(String source:new String[]{TARGET,FIRST_USE,"first_use_other_medication","consultation_unknown_diagnosis"}) {
            ObjectNode changed=command.deepCopy();changed.put("sop_id",source);
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").put("sop_id",source);bad.withObject("transition").put("from_sop_id",source);
            rejects(changed,bad,"only first consultation source");
        }
        for(String control:new String[]{"pause","stop","handoff"}) {
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control",control);rejects(command,bad,"control "+control);
        }
        for(String phase:new String[]{"awaiting","active"}) {
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase",phase);rejects(command,bad,"native source must complete");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("phase",phase);rejects(command,bad,"source projection must complete");
        }
        ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","complete");rejects(command,bad,"dedicated source outcome");
        bad=valid.deepCopy();bad.withObject("transition").put("reason","diagnosis_unknown_confirmed");rejects(command,bad,"dedicated reason");
        bad=valid.deepCopy();bad.put("sop_run_id","first-run");bad.withObject("run_state").put("id","first-run");bad.withObject("transition").put("to_sop_run_id","first-run");rejects(command,bad,"independent run");
        bad=valid.deepCopy();bad.withObject("projection").withObject("slots").withObject("symptoms").put("value","头疼");rejects(command,bad,"inherited slots retained");
        for(String other:new String[]{"consultation_unknown_diagnosis","first_consultation_purchase",FIRST_USE,TARGET}) {
            bad=valid.deepCopy();bad.put("sop_id",other);bad.withObject("transition").put("to_sop_id",other);
            rejects(command,bad,"prevention takes priority over "+other);
        }
        ObjectNode sale=firstUseResult(binding);
        ObjectNode saleFacts=sale.withObject("previous_sop_run").withObject("projection").withObject("sales_facts");
        for(String field:new String[]{"preventive_care_intent","current_discomfort"})
            saleFacts.set(field,valid.path("projection").path("sales_facts").path(field).deepCopy());
        sale.withObject("previous_sop_run").withObject("projection").set("slots",valid.path("projection").path("slots").deepCopy());
        syncInherited(sale);
        ObjectNode saleCommand=command.deepCopy();saleCommand.withObject("context").put("new_customer_message",QUOTE+"，没有用过，推荐用药");
        rejects(saleCommand,sale,"confirmed preventive intent blocks otherwise valid first-use sales transition");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(replyPrepared,bad,"prepared archive immutable");
        for(String action:new String[]{"prepare","reply","reply_prepared","delivered"}) {
            ObjectNode resume=obj("action",action,"binding",binding,"sop_id",SOP,"sop_version","1","saved",valid,"prepared",prepared);
            accepts(resume,action.equals("prepare")?prepared:valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(resume,bad,"archive retained");
            bad=action.equals("prepare")?prepared.deepCopy():valid.deepCopy();bad.put("sop_run_id","replacement");bad.withObject("run_state").put("id","replacement");rejects(resume,bad,"resume run retained");
        }
        reassessmentContracts(binding,valid);
        for(String path:args)PythonReceptionReferralContractCheck.validateFixtures(path);
        System.out.println("PythonReceptionPreventiveCareContractCheck passed: evidence, completed intake, branch priority, independent history, continuation and current correction reassessment.");
    }
    static void reassessmentContracts(ObjectNode binding,ObjectNode saved) throws Exception {
        ObjectNode command=obj("action","reply","binding",binding,"sop_id",SOP,"sop_version","1","saved",saved,
                "context",obj("new_customer_message","其实膝盖疼","prior_messages",new ObjectNode[0]));
        ObjectNode previous=saved.deepCopy();previous.withObject("projection").put("stage","reassess");
        ObjectNode update=obj("field","symptoms","status","answered","value","膝盖疼","evidence","其实膝盖疼","source","current");
        previous.withObject("analysis").put("control","continue").set("updates",ConcernAnalysisContext.JSON.createArrayNode().add(update));
        previous.withObject("projection").withObject("slots").set("symptoms",update.deepCopy());
        ObjectNode valid=envelope("first_consultation","reassessment-run",binding);
        valid.set("previous_sop_run",previous);
        valid.set("transition",obj("from_sop_id",SOP,"from_sop_version","1","from_sop_run_id","preventive-run",
                "to_sop_id","first_consultation","to_sop_version","1","to_sop_run_id","reassessment-run","source_binding",binding,"reason","preventive_care_reassessment"));
        syncInherited(valid);accepts(command,valid);
        for(String property:new String[]{"source","status","evidence"}) {
            ObjectNode bad=valid.deepCopy();((ObjectNode)bad.path("previous_sop_run").path("analysis").path("updates").get(0)).put(property,property.equals("source")?"history":property.equals("status")?"unknown":"");
            rejects(command,bad,"reassessment current correction "+property);
        }
        ObjectNode unknown=valid.deepCopy();
        ((ObjectNode)unknown.path("previous_sop_run").path("analysis").path("updates").get(0)).put("field","diagnosis").put("status","unknown");
        accepts(command,unknown);
        ((ObjectNode)unknown.path("previous_sop_run").path("analysis").path("updates").get(0)).put("status","declined");
        accepts(command,unknown);
        ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("stage","offer_product");rejects(command,bad,"reassessment stage");
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("control","stop");rejects(command,bad,"reassessment control");
        ObjectNode next=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",valid);accepts(next,valid);
        bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(next,bad,"reassessment first consultation retains archive");
    }
}
