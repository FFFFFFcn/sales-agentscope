package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

/** Validates Python-produced synthetic envelopes without executing Python, a model or a business API. */
public final class PythonNegativeContinuationContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final ArrayNode checks=JSON.createArrayNode();
    private static void accepts(ObjectNode command,ObjectNode result,String label)throws Exception {
        try{new PythonReception(ignored->result.deepCopy()).run(command.deepCopy());checks.add(label);}
        catch(IOException failure){throw new AssertionError("rejected valid continuation: "+label,failure);}
    }
    private static void rejects(ObjectNode command,ObjectNode result,String label)throws Exception {
        try{new PythonReception(ignored->result.deepCopy()).run(command.deepCopy());throw new AssertionError("accepted invalid continuation: "+label);}
        catch(IOException expected){if(!expected.getMessage().contains("mismatch"))throw new AssertionError("unexpected rejection: "+label,expected);checks.add(label);}
    }
    private static ObjectNode step(ObjectNode envelope){return (ObjectNode)envelope.path("run_state").path("steps").get(0);}
    private static ObjectNode previous(ObjectNode result){return (ObjectNode)result.path("previous_sop_run");}
    private static ObjectNode facts(ObjectNode result){return (ObjectNode)result.path("previous_sop_run").path("projection").path("sales_facts");}
    private static void syncFacts(ObjectNode result) {
        JsonNode facts=facts(result);step(previous(result)).set("sales_facts",facts.deepCopy());
        result.withObject("projection").set("sales_facts",facts.deepCopy());step(result).set("sales_facts",facts.deepCopy());
    }
    private static ObjectNode fact(String status,String quote,ObjectNode command) {
        ObjectNode value=JSON.createObjectNode();value.put("field","safety_issue").put("status",status).put("value",quote).put("evidence",quote).put("source","current");
        value.set("request_id",command.path("binding").path("request_id"));value.set("through_seq",command.path("binding").path("through_seq"));return value;
    }
    private static void persistedDetail(ObjectNode command,ObjectNode result,String detail) {
        ObjectNode saved=(ObjectNode)command.path("saved"),savedFacts=(ObjectNode)saved.path("projection").path("sales_facts");
        savedFacts.remove("safety_issue");savedFacts.withObject("feedback_detail").put("status","answered").put("value",detail).put("evidence",detail);
        step(saved).set("sales_facts",savedFacts.deepCopy());facts(result).remove("safety_issue");
        facts(result).withObject("feedback_detail").put("status","answered").put("value",detail).put("evidence",detail);syncFacts(result);
    }
    public static void main(String[] args)throws Exception {
        if(args.length<1)throw new IllegalArgumentException("Pass the Python continuation fixture JSON path");
        JsonNode recorded=JSON.readTree(Files.readString(Path.of(args[0])));JsonNode cases=recorded.path("cases");
        if(!cases.isArray()||cases.size()<8)throw new AssertionError("expected prepare/reply fixtures for acceptance, price, link and explicit denial");
        ObjectNode command=null,valid=null;
        for(JsonNode row:cases) {
            ObjectNode input=(ObjectNode)row.path("command"),result=(ObjectNode)row.path("result");
            accepts(input,result,"recorded "+row.path("case").asText());
            if(row.path("case").asText().equals("accept-prepare")){command=input.deepCopy();valid=result.deepCopy();}
        }
        if(command==null)throw new AssertionError("missing accept-prepare fixture");
        ObjectNode historical=command.deepCopy();historical.withObject("context").withArray("prior_messages").removeAll().addObject().put("role","user").put("content","之前用了两天");
        ObjectNode supplemental=valid.deepCopy(),duration=fact("answered","之前用了两天",historical);duration.put("field","used_duration").put("source","prior:0");
        facts(supplemental).set("used_duration",duration);syncFacts(supplemental);ObjectNode durationUpdate=duration.deepCopy();durationUpdate.remove(java.util.List.of("request_id","through_seq"));
        previous(supplemental).withObject("analysis").withArray("updates").add(durationUpdate);supplemental.set("analysis",previous(supplemental).path("analysis").deepCopy());
        accepts(historical,supplemental,"newly extracted historical facts may supplement the saved source using real customer quotes");
        ((ObjectNode)historical.path("context").path("prior_messages").get(0)).put("role","assistant");rejects(historical,supplemental,"salesperson history cannot create a customer fact");
        ObjectNode changed=command.deepCopy();changed.putNull("saved");rejects(changed,valid,"requires persisted source run");
        changed=command.deepCopy();changed.withObject("saved").put("sop_run_id","another-source");rejects(changed,valid,"saved source run identity");
        changed=command.deepCopy();changed.withObject("saved").withObject("binding").put("conversation_id","another");rejects(changed,valid,"saved source conversation");
        changed=command.deepCopy();changed.withObject("saved").withObject("binding").set("through_seq",changed.path("binding").path("through_seq"));rejects(changed,valid,"saved source must precede this turn");

        ObjectNode invalid=valid.deepCopy();invalid.withObject("transition").put("reason","positive_feedback_confirmed");rejects(command,invalid,"dedicated transition reason required");
        invalid=valid.deepCopy();invalid.put("sop_run_id",previous(invalid).path("sop_run_id").asText());invalid.withObject("run_state").set("id",invalid.path("sop_run_id"));rejects(command,invalid,"new independent target run required");
        for(String key:new String[]{"route_source","offered_package","followup_complete"}) {
            invalid=valid.deepCopy();previous(invalid).withObject("projection").remove(key);rejects(command,invalid,"source requires "+key);
        }
        invalid=valid.deepCopy();previous(invalid).withObject("projection").withObject("package").put("total",1);rejects(command,invalid,"source package must match original approved catalog");
        invalid=valid.deepCopy();step(previous(invalid)).put("course_offer_delivered",false);rejects(command,invalid,"source explanation must be delivered");
        invalid=valid.deepCopy();step(previous(invalid)).put("course_offer_request_id","unrelated");rejects(command,invalid,"explanation request must match saved source and projection");
        invalid=valid.deepCopy();step(previous(invalid)).withObject("deliveries").remove(step(previous(invalid)).path("course_offer_request_id").asText());rejects(command,invalid,"actual explanation request needs a receipt");
        changed=command.deepCopy();step((ObjectNode)changed.path("saved")).withObject("deliveries").removeAll();rejects(changed,valid,"cannot add source receipts only in transition output");
        invalid=valid.deepCopy();facts(invalid).withObject("negative_feedback").put("status","unknown");syncFacts(invalid);rejects(command,invalid,"retain genuine negative feedback");
        invalid=valid.deepCopy();facts(invalid).set("positive_feedback",facts(invalid).path("negative_feedback").deepCopy());syncFacts(invalid);rejects(command,invalid,"cannot invent positive feedback to enter purchase flow");

        for(String control:new String[]{"pause","stop","handoff"}) {
            invalid=valid.deepCopy();previous(invalid).withObject("projection").put("control",control);step(previous(invalid)).put("control",control);rejects(command,invalid,"source control blocks "+control);
            invalid=valid.deepCopy();previous(invalid).withObject("analysis").put("control",control);invalid.set("analysis",previous(invalid).path("analysis").deepCopy());rejects(command,invalid,"current analysis blocks "+control);
            invalid=valid.deepCopy();invalid.withObject("projection").put("control",control);step(invalid).put("control",control);rejects(command,invalid,"target control blocks "+control);
        }
        for(String status:new String[]{"answered","unknown"}) {
            invalid=valid.deepCopy();facts(invalid).withObject("safety_issue").put("status",status);syncFacts(invalid);rejects(command,invalid,"unresolved or real safety issue blocks "+status);
        }
        for(String denial:new String[]{"没有用后不适","没有新的不舒服"}) {
            changed=command.deepCopy();invalid=valid.deepCopy();persistedDetail(changed,invalid,denial);accepts(changed,invalid,"explicit denial remains valid: "+denial);
        }
        changed=command.deepCopy();invalid=valid.deepCopy();persistedDetail(changed,invalid,"没有头晕但胃痛");rejects(changed,invalid,"partial denial cannot dismiss another adverse symptom");
        invalid=valid.deepCopy();facts(invalid).remove("safety_issue");facts(invalid).withObject("feedback_detail").put("value","没有改善").put("evidence","没有改善");syncFacts(invalid);rejects(command,invalid,"absence of discomfort report is not an explicit denial");
        invalid=valid.deepCopy();facts(invalid).withObject("defer_purchase").put("status","answered");syncFacts(invalid);rejects(command,invalid,"purchase deferral blocks continuation");
        invalid=valid.deepCopy();previous(invalid).withObject("analysis").withArray("updates").removeAll();invalid.set("analysis",previous(invalid).path("analysis").deepCopy());rejects(command,invalid,"current transaction request required");
        invalid=valid.deepCopy();((ObjectNode)previous(invalid).path("analysis").path("updates").get(0)).put("source","prior:0");invalid.set("analysis",previous(invalid).path("analysis").deepCopy());rejects(command,invalid,"old transaction intent cannot start this continuation");
        changed=command.deepCopy();changed.withObject("context").put("new_customer_message","你好");rejects(changed,valid,"transaction evidence must quote current customer message");
        invalid=valid.deepCopy();invalid.withObject("analysis").put("fabricated",true);rejects(command,invalid,"target reuses exact original source analysis");
        invalid=valid.deepCopy();step(invalid).withObject("deliveries").withObject("invented").put("message_id","invented");rejects(command,invalid,"new run has no invented receipt");
        invalid=valid.deepCopy();step(invalid).put("quoted_package","bottles_12");invalid.withObject("projection").put("quoted_package","bottles_12");rejects(command,invalid,"generating quotation does not confirm quotation delivery");

        changed=command.deepCopy();changed.withObject("context").put("new_customer_message","可以，但用后胃痛");invalid=valid.deepCopy();
        ObjectNode detail=fact("answered","用后胃痛",changed);detail.put("field","feedback_detail");facts(invalid).set("feedback_detail",detail);syncFacts(invalid);
        ObjectNode detailUpdate=detail.deepCopy();detailUpdate.remove(java.util.List.of("request_id","through_seq"));previous(invalid).withObject("analysis").withArray("updates").add(detailUpdate);invalid.set("analysis",previous(invalid).path("analysis").deepCopy());
        rejects(changed,invalid,"new explicit adverse detail overrides old declined safety answer");
        changed=command.deepCopy();changed.withObject("context").put("new_customer_message","可以，但我要退款");invalid=valid.deepCopy();
        ObjectNode refund=fact("answered","我要退款",changed);refund.put("field","refund_request");facts(invalid).set("refund_request",refund);syncFacts(invalid);
        ObjectNode refundUpdate=refund.deepCopy();refundUpdate.remove(java.util.List.of("request_id","through_seq"));previous(invalid).withObject("analysis").withArray("updates").add(refundUpdate);invalid.set("analysis",previous(invalid).path("analysis").deepCopy());
        rejects(changed,invalid,"current refund cannot continue the sales SOP even if model leaves control unchanged");

        ObjectNode preparedReply=command.deepCopy();preparedReply.put("action","reply_prepared").set("prepared",valid);
        invalid=valid.deepCopy();invalid.put("reply_text","本轮完整报价。");previous(invalid).withObject("analysis").put("tampered",true);invalid.set("analysis",previous(invalid).path("analysis").deepCopy());
        rejects(preparedReply,invalid,"reply cannot replace prepared source analysis");
        ObjectNode evidence=JSON.createObjectNode();evidence.put("status","passed").put("scope","Python-produced synthetic envelopes; Java fake runner only").put("model_calls",0).put("business_writes",0).set("checks",checks);
        if(args.length>1)Files.writeString(Path.of(args[1]),JSON.writerWithDefaultPrettyPrinter().writeValueAsString(evidence)+"\n");
        System.out.println("PythonNegativeContinuationContractCheck passed: "+checks.size()+" checks; recorded Python transitions and rejection fences; no model, Python subprocess or business writes.");
    }
}
