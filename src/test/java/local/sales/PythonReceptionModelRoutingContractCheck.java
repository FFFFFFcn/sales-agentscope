package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic model-routing boundaries. No provider calls or customer writes. */
public final class PythonReceptionModelRoutingContractCheck {
    static final String[] TARGETS={"first_consultation_purchase","repurchase_positive_feedback",
            "repurchase_moderate_feedback","consultation_negative_feedback","first_use_other_medication",
            "internet_hospital_referral","consultation_unknown_diagnosis","preventive_care_consultation"};
    static final String QUOTE="没有哦";

    static ObjectNode decision(String target) {
        return obj("target_sop_id",target,"rationale","客户完成采集，依据完整对话选择后续流程",
                "evidence",QUOTE,"source","current");
    }

    static ObjectNode routed(String source,String target,ObjectNode binding) {
        ObjectNode previous=envelope(source,"source-run",binding);
        previous.withObject("projection").put("phase","completed").put("outcome","incomplete").put("control","continue");
        previous.withObject("run_state").put("phase","completed");
        previous.withObject("projection").set("slots",obj("product_history",
                obj("status","answered","value",QUOTE,"evidence",QUOTE,"source","current")));
        previous.withObject("projection").set("sales_facts",obj("used_before",
                obj("status","declined","value",QUOTE,"evidence",QUOTE,"source","current")));
        previous.set("analysis",obj("control","continue","updates",new JsonNode[0],"routing_decision",decision(target)));
        ObjectNode result=envelope(target,"target-run",binding);
        result.withObject("projection").put("phase","awaiting").put("outcome","waiting").put("control","continue");
        result.withObject("run_state").put("phase","awaiting");
        result.withObject("projection").set("slots",previous.path("projection").path("slots").deepCopy());
        result.withObject("projection").set("sales_facts",previous.path("projection").path("sales_facts").deepCopy());
        result.set("analysis",previous.path("analysis").deepCopy());
        result.set("previous_sop_run",previous);
        result.set("transition",obj("reason","model_selected_next_sop","routing_decision",decision(target),
                "from_sop_id",source,"from_sop_version","1","from_sop_run_id","source-run",
                "to_sop_id",target,"to_sop_version","1","to_sop_run_id","target-run","source_binding",binding));
        return result;
    }

    static ObjectNode command(String source,ObjectNode binding) {
        ObjectNode oldBinding=binding.deepCopy();oldBinding.put("request_id","previous-request").put("through_seq",1);
        return obj("action","reply","binding",binding,"sop_id",source,"sop_version","1",
                "saved",envelope(source,"source-run",oldBinding),
                "context",obj("new_customer_message",QUOTE,"prior_messages",new JsonNode[0]));
    }

    static void syncFacts(ObjectNode result) {
        result.withObject("projection").set("sales_facts",result.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
    }

    static void syncDecision(ObjectNode result) {
        result.withObject("transition").set("routing_decision",result.path("previous_sop_run").path("analysis").path("routing_decision").deepCopy());
    }

    static void routes(ObjectNode binding)throws Exception {
        for(String source:new String[]{PythonReception.SOP_ID,PythonReception.OPENING_SOP_ID})for(String target:TARGETS) {
            ObjectNode valid=routed(source,target,binding),request=command(source,binding);
            accepts(request,valid);
            for(String outcome:new String[]{"complete","incomplete","referral","unknown_diagnosis","preventive_care"}) {
                ObjectNode terminal=valid.deepCopy();terminal.withObject("previous_sop_run").withObject("projection").put("outcome",outcome);
                accepts(request,terminal);
            }
            // Java does not infer the chosen business route from boolean facts or Chinese vocabulary.
            ObjectNode autonomous=valid.deepCopy();autonomous.withObject("previous_sop_run").withObject("projection")
                    .withObject("sales_facts").withObject("used_before").put("status","refused");syncFacts(autonomous);accepts(request,autonomous);
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(request,bad,"native source must complete");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("phase","awaiting");rejects(request,bad,"source projection must complete");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","waiting");rejects(request,bad,"source terminal outcome required");
            bad=valid.deepCopy();bad.withObject("projection").withObject("slots").put("invented",true);rejects(request,bad,"preserve slots");
            bad=valid.deepCopy();bad.withObject("projection").withObject("sales_facts").put("invented",true);rejects(request,bad,"preserve facts");
            for(String control:new String[]{"pause","stop","handoff"})for(String container:new String[]{"analysis","projection"}) {
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject(container).put("control",control);rejects(request,bad,"respect source "+container+" "+control);
            }
            ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=request.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode finish=request.deepCopy();finish.put("action","reply_prepared").set("prepared",prepared);accepts(finish,valid);
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(finish,bad,"prepared source archive immutable");
            ObjectNode delivered=obj("action","delivered","binding",binding,"sop_id",target,"sop_version","1","saved",valid);accepts(delivered,valid);
            bad=valid.deepCopy();bad.withObject("transition").put("tampered",true);rejects(delivered,bad,"delivery transition immutable");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(delivered,bad,"delivery source archive immutable");
            bad=valid.deepCopy();bad.put("sop_run_id","different-run").withObject("run_state").put("id","different-run");rejects(delivered,bad,"delivery preserves current run");
            ObjectNode wrongDelivery=delivered.deepCopy();wrongDelivery.withObject("binding").put("request_id","another-request");
            ObjectNode boundWrong=valid.deepCopy();boundWrong.set("binding",wrongDelivery.path("binding").deepCopy());rejects(wrongDelivery,boundWrong,"receipt is bound to its request");
            ObjectNode followup=request.deepCopy();followup.put("sop_id",target).set("saved",valid.deepCopy());
            followup.withObject("binding").put("request_id","next-turn").put("through_seq",3);
            ObjectNode continued=valid.deepCopy();continued.set("binding",followup.path("binding").deepCopy());accepts(followup,continued);
        }
    }

    static void provenance(ObjectNode binding)throws Exception {
        ObjectNode valid=routed(PythonReception.SOP_ID,TARGETS[0],binding),request=command(PythonReception.SOP_ID,binding);
        for(String mutation:new String[]{"target","rationale","blankEvidence","inventedEvidence","wrongSource","unknownSource","hugePrior","extraField","missingField"}) {
            ObjectNode bad=valid.deepCopy(),decision=bad.withObject("previous_sop_run").withObject("analysis").withObject("routing_decision");
            switch(mutation) {
                case "target" -> decision.put("target_sop_id",TARGETS[1]);
                case "rationale" -> decision.put("rationale","");
                case "blankEvidence" -> decision.put("evidence","");
                case "inventedEvidence" -> decision.put("evidence","客户没说过");
                case "wrongSource" -> decision.put("source","prior:0");
                case "unknownSource" -> decision.put("source","advisor");
                case "hugePrior" -> decision.put("source","prior:99999999999999999999");
                case "extraField" -> decision.put("invented",true);
                case "missingField" -> decision.remove("source");
            }
            syncDecision(bad);rejects(request,bad,"routing decision "+mutation);
        }
        ObjectNode bad=valid.deepCopy();bad.withObject("transition").withObject("routing_decision").put("rationale","changed");rejects(request,bad,"transition must match original decision");
        ObjectNode prior=valid.deepCopy();prior.withObject("previous_sop_run").withObject("analysis").withObject("routing_decision").put("source","prior:1");syncDecision(prior);
        ObjectNode priorRequest=request.deepCopy();priorRequest.withObject("context").put("new_customer_message","继续")
                .set("prior_messages",obj().arrayNode().add(obj("role","assistant","content","销售建议")).add(obj("role","user","content",QUOTE)));accepts(priorRequest,prior);
        ((ObjectNode)priorRequest.path("context").path("prior_messages").get(1)).put("role","assistant");rejects(priorRequest,prior,"evidence must belong to customer");
        for(String property:new String[]{"scope","conversation_id","request_id","through_seq"}) {
            bad=valid.deepCopy();bad.withObject("transition").withObject("source_binding").put(property,"different");rejects(request,bad,"exact source binding "+property);
        }
        for(String mutation:new String[]{"sourceVersion","targetVersion","oldRun","newRun","savedRun","sourceSop","forbiddenTarget"}) {
            bad=valid.deepCopy();ObjectNode changed=request.deepCopy();
            switch(mutation) {
                case "sourceVersion" -> bad.withObject("previous_sop_run").put("sop_version","2");
                case "targetVersion" -> bad.put("sop_version","2");
                case "oldRun" -> bad.withObject("previous_sop_run").withObject("run_state").put("id","wrong");
                case "newRun" -> bad.withObject("run_state").put("id","wrong");
                case "savedRun" -> changed.withObject("saved").put("sop_run_id","wrong");
                case "sourceSop" -> changed.put("sop_id","first_use_recommendation");
                case "forbiddenTarget" -> {bad.put("sop_id","first_use_recommendation");bad.withObject("transition").put("to_sop_id","first_use_recommendation");}
            }
            rejects(changed,bad,"routing identity "+mutation);
        }
    }

    static void priorities(ObjectNode binding)throws Exception {
        for(String target:TARGETS) {
            ObjectNode valid=routed(PythonReception.SOP_ID,target,binding),request=command(PythonReception.SOP_ID,binding);
            ObjectNode safety=valid.deepCopy();safety.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").set("safety_issue",obj("status","answered"));syncFacts(safety);
            if(java.util.Set.of(TARGETS[0],TARGETS[1],TARGETS[2],TARGETS[4]).contains(target))rejects(request,safety,"safety blocks selling "+target);
            else accepts(request,safety);
            ObjectNode refund=valid.deepCopy();refund.withObject("previous_sop_run").withObject("analysis").withArray("updates")
                    .add(obj("field","refund_request","status","answered","source","current","value","我要退款","evidence","我要退款"));
            rejects(request,refund,"current refund takes priority");
            ((ObjectNode)refund.path("previous_sop_run").path("analysis").path("updates").get(0)).put("source","prior:0");accepts(request,refund);
        }
        Method noDiscomfort=PythonReception.class.getDeclaredMethod("noPostUseDiscomfort",JsonNode.class);noDiscomfort.setAccessible(true);
        ObjectNode facts=obj("safety_issue",obj("status","refused"),"feedback_detail",obj("status","answered","value","没有用后不适"));
        check(!(Boolean)noDiscomfort.invoke(null,facts),"refusal is not absence of post-use discomfort");
        facts.withObject("safety_issue").put("status","declined");check((Boolean)noDiscomfort.invoke(null,facts),"explicit absence remains compatible");
        ObjectNode opening=PythonReceptionOpeningContractCheck.openingResult(binding,false);
        opening.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("usage_feedback")
                .put("status","refused").put("value","不想说").put("evidence","不想说");syncFacts(opening);
        ObjectNode openingCommand=obj("action","reply","binding",binding,"sop_id",PythonReception.OPENING_SOP_ID,"sop_version","1",
                "context",obj("new_customer_message",PythonReceptionOpeningContractCheck.QUOTE+"，不想说"));accepts(openingCommand,opening);
    }

    static void activeDoctorRoutes(ObjectNode binding)throws Exception {
        for(String source:new String[]{"first_use_other_medication","first_use_recommendation","first_consultation_purchase",
                "repurchase_positive_feedback","repurchase_moderate_feedback","consultation_negative_feedback","preventive_care_consultation"}) {
            ObjectNode request=command(source,binding);
            for(String target:TARGETS)for(String phase:new String[]{"awaiting","completed"}) {
                ObjectNode valid=routed(source,target,binding);
                valid.withObject("previous_sop_run").withObject("run_state").put("phase",phase);
                valid.withObject("previous_sop_run").withObject("projection").put("phase",phase).put("outcome","waiting")
                        .put("stage","arbitrary_business_stage");
                if(!java.util.Set.of("internet_hospital_referral","consultation_unknown_diagnosis").contains(target)) {
                    rejects(request,valid,"active source cannot jump to another sales SOP: "+source+" -> "+target);continue;
                }
                accepts(request,valid);
                ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
                ObjectNode prepare=request.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
                ObjectNode finish=request.deepCopy();finish.put("action","reply_prepared").set("prepared",prepared);accepts(finish,valid);
                ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",target,"sop_version","1","saved",valid);accepts(delivery,valid);
                ObjectNode changed=valid.deepCopy();changed.withObject("previous_sop_run").withObject("projection").put("stage","different");rejects(finish,changed,"active source archive is frozen");
                for(String invalidPhase:new String[]{"running","pending","failed",""}) {
                    changed=valid.deepCopy();changed.withObject("previous_sop_run").withObject("run_state").put("phase",invalidPhase);rejects(request,changed,"active source phase "+invalidPhase);
                }
            }
        }
        for(String excluded:new String[]{PythonReception.REFUND_SOP_ID,"human_handoff","internet_hospital_referral","consultation_unknown_diagnosis"}) {
            ObjectNode valid=routed(excluded,"internet_hospital_referral",binding);rejects(command(excluded,binding),valid,"excluded source "+excluded);
        }
    }

    public static void main(String[] args)throws Exception {
        ObjectNode binding=obj("scope","model-routing-synthetic","conversation_id","conversation","request_id","request","through_seq",2);
        routes(binding);provenance(binding);priorities(binding);activeDoctorRoutes(binding);
        if(args.length>0) {
            JsonNode recording=ConcernAnalysisContext.JSON.readTree(Files.readString(Path.of(args[0])));int rows=0;
            for(JsonNode row:recording.path("rows")){accepts((ObjectNode)row.path("command"),(ObjectNode)row.path("result"));rows++;}
            check(rows>0,"native fixture has boundary rows");System.out.println("Native model-routing fixture passed: "+rows+" envelopes");
        }
        System.out.println("PythonReceptionModelRoutingContractCheck passed: model choice, completed source, exact provenance, identities, immutable prepare/delivery archives, safety and current-refund precedence, refusal semantics.");
    }
}
