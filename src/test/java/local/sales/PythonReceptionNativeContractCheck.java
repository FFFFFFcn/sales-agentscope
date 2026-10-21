package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** Cross-process contract against the real Python 2.0.9 SDK; no model or business calls. */
public final class PythonReceptionNativeContractCheck {
    public static void main(String[] args) throws Exception {
        PythonReception runtime=PythonReception.nativeRuntime();
        ObjectNode info=runtime.run(obj("action","inspect"));
        check(info.path("sdk_version").asText().equals("2.0.9"),"real Python SDK version");
        check(info.path("reply_result_version").asText().equals(PythonReception.REPLY_RESULT_VERSION),"native plaintext reply capability");
        check(info.path("delivery_ledger_version").asText().equals("actual-delivery-v1"),"native actual-delivery ledger capability");
        java.util.Set<String> registered=new java.util.HashSet<>();
        for(var row:info.path("registry")) {
            registered.add(row.path("sop_id").asText());
            check(row.path("sop_version").asText().equals("1"),"registered reception SOP version");
        }
        check(registered.equals(java.util.Set.of("first_consultation",PythonReception.OPENING_SOP_ID,
                "repurchase_positive_feedback",PythonReception.MODERATE_SOP_ID,"consultation_negative_feedback",
                "first_use_recommendation","first_use_other_medication","internet_hospital_referral",
                "consultation_unknown_diagnosis","preventive_care_consultation","first_consultation_purchase",
                PythonReception.REFUND_SOP_ID)),"exact registered reception SOPs");
        ObjectNode binding=obj("scope","native-check","conversation_id","synthetic","request_id","welcome","through_seq",1);
        ObjectNode command=obj("action","welcome","binding",binding,"saved",null,"sop_id","first_consultation","sop_version","1",
                "welcome_receipt",obj("conversation_id","synthetic","message_id","welcome-message","seq",1),"has_customer_message",false);
        ObjectNode welcome=runtime.run(command);
        check(welcome.path("run_state").path("steps").get(0).path("phase").asText().equals("completed"),"native welcome step completed");
        check(welcome.path("run_state").path("steps").get(1).path("phase").asText().equals("awaiting"),"native intake awaits customer");
        check(welcome.path("projection").path("question_target").isNull(),"welcome never invents customer answer or followup");
        ObjectNode delivered=runtime.run(obj("action","delivered","binding",binding,"saved",welcome,
                "sop_id","first_consultation","sop_version","1","delivery_receipt",obj("message_id","welcome-message")));
        ObjectNode twice=runtime.run(obj("action","delivered","binding",binding,"saved",delivered,
                "sop_id","first_consultation","sop_version","1","delivery_receipt",obj("message_id","welcome-message")));
        check(delivered.path("run_state").equals(twice.path("run_state")),"native restored delivery idempotent");
        check(twice.path("projection").path("optional_asked_count").asInt()==0,"welcome consumes no optional budget");
        ObjectNode replyCommand=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1");
        String longBody="长".repeat(8001)+"🪷";
        PythonReception publicRuntime=new PythonReception(c -> obj("version",PythonReception.VERSION,
                "engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","binding",c.path("binding").deepCopy(),
                "reply_result_version",PythonReception.REPLY_RESULT_VERSION,"reply_text",longBody,
                "agent_state","unusable optional state","sop_id","missing-optional-sop"));
        ObjectNode publicReply=publicRuntime.run(replyCommand);
        check(publicReply.path("reply_text").asText().equals(longBody),"8001+ Unicode body crosses Java unchanged");
        check(!publicReply.path("sop_state_usable").asBoolean(true),"invalid optional SOP state is not adopted");
        check(publicReply.path("metadata").path("errors").get(0).path("stage").asText().equals("sop_projection"),"metadata error is independent");
        PythonReception emptyRuntime=new PythonReception(c -> obj("version",PythonReception.VERSION,
                "engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","binding",c.path("binding").deepCopy(),
                "reply_result_version",PythonReception.REPLY_RESULT_VERSION,"reply_text",""));
        check(emptyRuntime.run(replyCommand).path("reply_text").asText().isEmpty(),"empty body stays empty without fallback");
        PythonReception wrongBinding=new PythonReception(c -> obj("version",PythonReception.VERSION,
                "engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","binding",obj("conversation_id","foreign"),
                "reply_result_version",PythonReception.REPLY_RESULT_VERSION,"reply_text","must not send"));
        try {wrongBinding.run(replyCommand);throw new AssertionError("Foreign reply binding was accepted");}
        catch(java.io.IOException expected) {check(expected.getMessage().equals("python_reception_binding_or_version_mismatch"),"host binding still enforced");}
        PythonReception wrongProtocol=new PythonReception(c -> obj("version",PythonReception.VERSION,
                "engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","binding",c.path("binding").deepCopy(),
                "reply_text","legacy result"));
        try {wrongProtocol.run(replyCommand);throw new AssertionError("Missing reply protocol was accepted");}
        catch(java.io.IOException expected) {check(expected.getMessage().equals("python_reception_reply_protocol_mismatch"),"new reply protocol is explicit");}
        System.out.println("PythonReceptionNativeContractCheck passed: real Python process, 2.0.9 SOPEngine, registry, welcome receipt, serialized restore, delivery idempotency; no model/business calls.");
    }
}
