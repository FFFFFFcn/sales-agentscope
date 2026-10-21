package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic identity checks for the other-medication SOP; no customer writes. */
public final class PythonReceptionMedicationContractCheck {
    static final String MEDICATION="first_use_other_medication";
    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        for(String source:new String[]{"first_consultation","first_use_recommendation"}) {
            ObjectNode valid=firstUseResult(binding);
            valid.put("sop_id",MEDICATION).put("sop_run_id","medication-run");
            valid.withObject("run_state").put("id","medication-run").put("phase","awaiting");
            ObjectNode previous=valid.withObject("previous_sop_run");
            previous.put("sop_id",source);
            previous.withObject("run_state").put("phase","awaiting");
            previous.withObject("projection").put("outcome","waiting");
            ObjectNode facts=obj("used_before",obj("status","declined","value","没使用过","evidence","没使用过，有在用其他的药"),
                    "other_medication",obj("status","answered","value","有在用其他的药","evidence","没使用过，有在用其他的药"));
            previous.withObject("projection").set("sales_facts",facts);
            valid.withObject("projection").set("sales_facts",facts.deepCopy());
            valid.withObject("transition").put("from_sop_id",source).put("to_sop_id",MEDICATION)
                    .put("to_sop_run_id","medication-run").put("reason","other_medication_confirmed");
            ObjectNode command=obj("action","reply","binding",binding,"sop_id",source,"sop_version","1","saved",null,
                    "context",obj("new_customer_message","没使用过，有在用其他的药","prior_messages",new ObjectNode[0]));
            accepts(command,valid);
            for(String field:new String[]{"used_before","other_medication"}) {
                ObjectNode bad=valid.deepCopy();
                bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("status","unknown");
                bad.withObject("projection").set("sales_facts",bad.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
                rejects(command,bad,"medication requires grounded "+field);
            }
            ObjectNode bad=command.deepCopy();bad.withObject("context").put("new_customer_message","你好");rejects(bad,valid,"customer evidence required");
            bad=valid.deepCopy();bad.withObject("transition").put("reason","other");rejects(command,bad,"reason required");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control","pause");rejects(command,bad,"pause respected");
            ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
            ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",MEDICATION,"sop_version","1","saved",valid);accepts(delivery,valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,bad,"archive retained");
            ObjectNode wrong=command.deepCopy();wrong.put("sop_id",TARGET);rejects(wrong,valid,"repurchase cannot enter medication SOP");
        }
        System.out.println("PythonReceptionMedicationContractCheck passed: entry, source run identity, evidence, preparation, pause and delivery archive.");
    }
}
