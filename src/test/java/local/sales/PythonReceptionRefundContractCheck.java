package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Customer-message refund routing and archive contracts; no model or business writes. */
public final class PythonReceptionRefundContractCheck {
    static final String REFUND=PythonReception.REFUND_SOP_ID;
    static final String MESSAGE="处方已经开了，还没发货，我坚决退款";
    static final String[] SOURCES={"first_consultation",PythonReception.OPENING_SOP_ID,"repurchase_positive_feedback",PythonReception.MODERATE_SOP_ID,"consultation_negative_feedback",
            "first_use_recommendation","first_use_other_medication","internet_hospital_referral",
            "consultation_unknown_diagnosis","first_consultation_purchase","preventive_care_consultation"};

    static ObjectNode command(String source,ObjectNode binding) {
        ObjectNode saved=envelope(source,"source-run",obj("scope","synthetic","conversation_id","c","request_id","r1","through_seq",2));
        saved.withObject("run_state").put("phase","awaiting");
        return obj("action","reply","binding",binding,"sop_id",source,"sop_version","1","saved",saved,
                "context",obj("new_customer_message",MESSAGE,"prior_messages",new ObjectNode[0]));
    }

    static ObjectNode refundResult(String source,ObjectNode binding) {
        ObjectNode request=obj("field","refund_request","status","answered","value","坚决退款","evidence","我坚决退款",
                "source","current","request_id",binding.path("request_id"),"through_seq",binding.path("through_seq"));
        ObjectNode facts=obj("refund_request",request);
        ObjectNode slots=obj("location",obj("status","answered","value","膝盖","evidence","膝盖","source","prior:0"));
        ObjectNode previous=envelope(source,"source-run",binding);
        previous.withObject("run_state").put("phase","awaiting");
        previous.withObject("projection").put("phase","awaiting").put("outcome","waiting").set("sales_facts",facts);
        previous.withObject("projection").set("slots",slots);
        previous.set("analysis",obj("control","continue","updates",new ObjectNode[]{request.deepCopy()}));
        ObjectNode result=envelope(REFUND,"refund-run",binding);
        result.withObject("run_state").put("phase","awaiting");
        result.withObject("projection").put("phase","awaiting").put("outcome","waiting")
                .put("fact_basis","customer_messages").put("completion_basis","conversation_only").set("sales_facts",facts.deepCopy());
        result.withObject("projection").set("slots",slots.deepCopy());
        result.set("previous_sop_run",previous);
        result.set("transition",obj("from_sop_id",source,"from_sop_version","1","from_sop_run_id","source-run",
                "to_sop_id",REFUND,"to_sop_version","1","to_sop_run_id","refund-run",
                "reason","customer_refund_requested","source_binding",binding));
        return result;
    }

    static ObjectNode prepare(ObjectNode value,ObjectNode binding) {
        ObjectNode prepared=value.deepCopy();
        prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        return prepared;
    }

    static ObjectNode refundFact(ObjectNode result) {
        return result.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("refund_request");
    }

    static void copyFacts(ObjectNode result) {
        result.withObject("projection").set("sales_facts",result.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
    }

    static void entryContracts(ObjectNode binding) throws Exception {
        for(String source:SOURCES) {
            ObjectNode command=command(source,binding),valid=refundResult(source,binding);
            accepts(command,valid);
            for(String phase:new String[]{"active","awaiting","completed"}) {
                ObjectNode pending=valid.deepCopy();
                pending.withObject("previous_sop_run").withObject("run_state").put("phase",phase);
                pending.withObject("previous_sop_run").withObject("projection").put("phase",phase);
                accepts(command,pending);
            }
            ObjectNode safety=valid.deepCopy();
            safety.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                    .set("safety_issue",obj("status","answered","value","胃不舒服","evidence","胃不舒服","source","current"));
            copyFacts(safety);accepts(command,safety);
        }
        ObjectNode command=command("first_consultation",binding),valid=refundResult("first_consultation",binding);
        ObjectNode initial=command.deepCopy();initial.putNull("saved");accepts(initial,valid);
        for(String source:new String[]{"another_sop",REFUND}) {
            ObjectNode badCommand=command.deepCopy();badCommand.put("sop_id",source);
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").put("sop_id",source);
            bad.withObject("transition").put("from_sop_id",source);
            rejects(badCommand,bad,"refund only from a registered non-refund source: "+source);
        }
        ObjectNode bad=valid.deepCopy();bad.put("sop_run_id","source-run");bad.withObject("run_state").put("id","source-run");
        bad.withObject("transition").put("to_sop_run_id","source-run");rejects(command,bad,"refund run independent from unfinished source");
        bad=valid.deepCopy();bad.withObject("run_state").put("id","different-run");rejects(command,bad,"target run ID matches native state");
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("id","different-run");rejects(command,bad,"source run ID matches native state");
        for(String control:new String[]{"handoff","pause","stop"}) {
            for(String container:new String[]{"analysis","projection"}) {
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject(container).put("control",control);
                rejects(command,bad,"current "+container+" "+control+" blocks refund routing");
            }
        }
        for(String field:new String[]{"reason","from_sop_id","from_sop_version","from_sop_run_id","to_sop_id","to_sop_version","to_sop_run_id"}) {
            bad=valid.deepCopy();bad.withObject("transition").put(field,"tampered");rejects(command,bad,"transition "+field);
        }
        for(String field:new String[]{"sop_version","version","engine","sdk_version","sop_id"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").put(field,"tampered");rejects(command,bad,"source "+field);
        }
        bad=valid.deepCopy();bad.put("sop_version","2");rejects(command,bad,"refund version fixed");
        for(String where:new String[]{"previous_sop_run","transition"}) {
            for(String field:new String[]{"scope","conversation_id","request_id","through_seq"}) {
                bad=valid.deepCopy();bad.withObject(where).withObject(where.equals("transition")?"source_binding":"binding").put(field,"other");
                rejects(command,bad,"source "+where+" binding "+field);
            }
        }
        for(String field:new String[]{"scope","conversation_id"}) {
            ObjectNode badCommand=command.deepCopy();badCommand.withObject("saved").withObject("binding").put(field,"other");
            rejects(badCommand,valid,"saved "+field+" must match current conversation");
        }
        ObjectNode badCommand=command.deepCopy();badCommand.withObject("saved").put("sop_run_id","other");
        rejects(badCommand,valid,"saved source run cannot change");
        for(String field:new String[]{"sales_facts","slots"}) {
            bad=valid.deepCopy();bad.withObject("projection").withObject(field).put("invented","state");
            rejects(command,bad,"refund target inherits identical "+field);
        }
        for(String field:new String[]{"fact_basis","completion_basis"}) {
            bad=valid.deepCopy();bad.withObject("projection").put(field,"business_api");rejects(command,bad,"refund "+field);
        }
        bad=valid.deepCopy();bad.remove("previous_sop_run");rejects(command,bad,"source archive required");
        bad=valid.deepCopy();bad.remove("transition");rejects(command,bad,"transition metadata required");
    }

    static void evidenceContracts(ObjectNode binding) throws Exception {
        ObjectNode command=command("first_consultation",binding),valid=refundResult("first_consultation",binding);
        for(String field:new String[]{"status","source","evidence","value","request_id","through_seq"}) {
            ObjectNode bad=valid.deepCopy();
            refundFact(bad).put(field,switch(field){case "status"->"unknown";case "source"->"prior:0";case "request_id"->"r1";case "through_seq"->"2";default->"编造";});
            copyFacts(bad);rejects(command,bad,"refund must have current original evidence: "+field);
        }
        ObjectNode historical=command.deepCopy();
        historical.withObject("context").put("new_customer_message","谢谢").withArray("prior_messages")
                .add(obj("role","user","content",MESSAGE));
        rejects(historical,valid,"historical refund evidence cannot trigger a new refund transition");
        ObjectNode assistant=command.deepCopy();
        assistant.withObject("context").put("new_customer_message","好的").withArray("prior_messages")
                .add(obj("role","assistant","content",MESSAGE));
        rejects(assistant,valid,"assistant reply cannot trigger refund");
        ObjectNode bad=valid.deepCopy();
        bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").remove("refund_request");
        copyFacts(bad);rejects(command,bad,"refund request required");
    }

    static void continuationContracts(ObjectNode binding) throws Exception {
        ObjectNode command=command("first_consultation",binding),valid=refundResult("first_consultation",binding),prepared=prepare(valid,binding);
        ObjectNode prepareCommand=command.deepCopy();prepareCommand.put("action","prepare");accepts(prepareCommand,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("changed",true);
        rejects(replyPrepared,bad,"source archive immutable after prepare");
        bad=valid.deepCopy();bad.put("sop_run_id","changed-run");bad.withObject("run_state").put("id","changed-run");
        bad.withObject("transition").put("to_sop_run_id","changed-run");rejects(replyPrepared,bad,"prepared refund run fixed");
        for(String action:new String[]{"prepare","reply","reply_prepared","delivered"}) {
            ObjectNode resume=obj("action",action,"binding",binding,"sop_id",REFUND,"sop_version","1","saved",valid,"prepared",prepared);
            ObjectNode result=action.equals("prepare")?prepared:valid;
            accepts(resume,result);
            bad=result.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(resume,bad,"refund continuation retains archive: "+action);
            bad=result.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("changed",true);rejects(resume,bad,"refund continuation archive immutable: "+action);
            bad=result.deepCopy();bad.put("sop_run_id","changed-run");bad.withObject("run_state").put("id","changed-run");rejects(resume,bad,"refund continuation run fixed: "+action);
        }
        ObjectNode nextBinding=binding.deepCopy();nextBinding.put("request_id","r3").put("through_seq",5);
        ObjectNode next=valid.deepCopy();next.set("binding",nextBinding);
        ObjectNode resume=obj("action","reply","binding",nextBinding,"sop_id",REFUND,"sop_version","1","saved",valid);
        accepts(resume,next);
        resume.put("action","delivered");rejects(resume,next,"delivery cannot rebind to a different request");
        for(String field:new String[]{"scope","conversation_id"}) {
            ObjectNode wrong=nextBinding.deepCopy();wrong.put(field,"other");next.set("binding",wrong);
            rejects(obj("action","reply","binding",wrong,"sop_id",REFUND,"sop_version","1","saved",valid),next,"refund cannot cross "+field);
        }
        ObjectNode direct=valid.deepCopy();direct.remove(java.util.List.of("transition","previous_sop_run"));
        rejects(obj("action","reply","binding",binding,"sop_id",REFUND,"sop_version","1","saved",null),direct,
                "formal refund entry requires a current-request transition");
        ObjectNode customer=obj();
        Method remember=HarnessServer.class.getDeclaredMethod("rememberReceptionRun",ObjectNode.class,ObjectNode.class);remember.setAccessible(true);
        remember.invoke(null,customer,command.path("saved"));remember.invoke(null,customer,valid);
        check(customer.path("reception_sop_runs").path("c").size()==2,"refund has independent source and target run records");
        check(customer.path("reception_sop_runs").path("c").path("source-run").equals(valid.path("previous_sop_run")),"unfinished source is archived intact");
        check(customer.path("reception_runs").path("c").path("sop_run_id").asText().equals("refund-run"),"refund becomes active run");
    }

    static void validateFixtures(String path) throws Exception {
        JsonNode file=ConcernAnalysisContext.JSON.readTree(Files.readString(Path.of(path)));
        JsonNode rows=file.isArray()?file:file.path("rows");
        check(rows.isArray()&&!rows.isEmpty(),"native refund fixtures required");
        int count=0;
        for(JsonNode row:rows) {
            check(row.path("command").isObject()&&row.path("result").isObject(),"native fixture objects");
            ObjectNode command=(ObjectNode)row.path("command"),result=(ObjectNode)row.path("result");
            try {accepts(command,result);}
            catch(java.io.IOException failure) {throw new java.io.IOException("native refund fixture "+count+" scenario="+row.path("scenario").asText()+" action="+command.path("action").asText()+": "+failure.getMessage(),failure);}
            count++;
        }
        System.out.println("PythonReceptionRefundContractCheck native fixtures passed: "+count+" envelopes from "+path);
    }

    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        entryContracts(binding);evidenceContracts(binding);continuationContracts(binding);
        for(String path:args)validateFixtures(path);
        System.out.println("PythonReceptionRefundContractCheck passed: "+SOURCES.length+" registered sources, unfinished source entry, current customer evidence, immutable independent run/archive, identical inherited facts/slots, explicit handoff protection and conversation-only completion; no model/business writes.");
    }
}
