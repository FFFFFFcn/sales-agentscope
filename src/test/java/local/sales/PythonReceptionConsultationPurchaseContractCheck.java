package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Synthetic transition fences for post-consultation purchase; no customer writes. */
public final class PythonReceptionConsultationPurchaseContractCheck {
    static final String PURCHASE="first_consultation_purchase";
    static ObjectNode purchaseResult(String source,ObjectNode binding,String field) {
        ObjectNode previous=envelope(source,"source-run",binding);
        if(!source.equals(PythonReception.SOP_ID)) {
            previous.withObject("run_state").put("phase","awaiting");
            previous.withObject("projection").put("phase","awaiting").put("outcome","waiting");
        }
        previous.withObject("projection").put("product_introduced",true).set("sales_facts",obj("used_before",obj("status","unknown")));
        previous.set("analysis",obj("control","continue","updates",new ObjectNode[]{
                obj("field",field,"status","answered","source","current","value","这个贵吗","evidence","这个贵吗")}));
        ObjectNode result=envelope(PURCHASE,"purchase-run",binding);
        result.withObject("run_state").put("phase","awaiting");
        result.withObject("projection").put("phase","awaiting").put("outcome","waiting")
                .set("sales_facts",previous.path("projection").path("sales_facts").deepCopy());
        result.set("previous_sop_run",previous);
        result.set("transition",obj("from_sop_id",source,"from_sop_version","1","from_sop_run_id","source-run",
                "to_sop_id",PURCHASE,"to_sop_version","1","to_sop_run_id","purchase-run","source_binding",binding,
                "reason","consultation_purchase_requested"));
        return result;
    }
    static void syncFacts(ObjectNode result) {
        result.withObject("projection").set("sales_facts",result.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
    }
    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        for(String source:new String[]{PythonReception.SOP_ID,FIRST_USE,"first_use_other_medication"}) {
            ObjectNode valid=purchaseResult(source,binding,"price_inquiry");
            ObjectNode saved=(ObjectNode)valid.path("previous_sop_run").deepCopy();
            saved.withObject("binding").put("request_id","r1").put("through_seq",2);
            ObjectNode command=obj("action","reply","binding",binding,"sop_id",source,"sop_version","1","saved",saved,
                    "context",obj("new_customer_message","这个贵吗","prior_messages",new ObjectNode[0]));
            accepts(command,valid);
            for(String field:new String[]{"recommendation_intent","product_ack","suitability_inquiry","price_inquiry","price_objection",
                    "package_choice","package_acceptance","quote_confirmation","request_link"})accepts(command,purchaseResult(source,binding,field));
            ObjectNode declined=valid.deepCopy();declined.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                    .withObject("used_before").put("status","declined");syncFacts(declined);accepts(command,declined);
            for(String blocker:new String[]{"used_before","safety_issue","defer_purchase"}) {
                ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                        .set(blocker,obj("status","answered"));syncFacts(bad);rejects(command,bad,"answered blocker "+blocker);
            }
            for(String control:new String[]{"pause","stop","handoff"}) {
                ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("control",control);
                rejects(command,bad,"analysis control "+control);
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control",control);
                rejects(command,bad,"projection control "+control);
            }
            for(String mutation:new String[]{"prior","declined","invented","value","field","missing","used_before"}) {
                ObjectNode bad=valid.deepCopy();var updates=bad.withObject("previous_sop_run").withObject("analysis").withArray("updates");
                ObjectNode update=(ObjectNode)updates.get(0);
                switch(mutation) {
                    case "prior" -> update.put("source","prior:0");
                    case "declined" -> update.put("status","declined");
                    case "invented" -> update.put("evidence","编造");
                    case "value" -> update.put("value","编造");
                    case "field" -> update.put("field","diagnosis");
                    case "missing" -> updates.removeAll();
                    case "used_before" -> updates.add(obj("field","used_before","status","answered","source","current","value","用过","evidence","用过"));
                }
                rejects(command,bad,"requires current purchase evidence: "+mutation);
            }
            ObjectNode bad=command.deepCopy();bad.withObject("context").put("new_customer_message","你好");rejects(bad,valid,"current customer quote");
            bad=valid.deepCopy();bad.withObject("transition").put("reason","other");rejects(command,bad,"reason");
            bad=valid.deepCopy();bad.withObject("projection").withObject("sales_facts").put("invented",true);rejects(command,bad,"facts preserved");
            bad=command.deepCopy();bad.withObject("saved").put("sop_run_id","wrong-run");rejects(bad,valid,"saved run identity");
            if(source.equals(PythonReception.SOP_ID)) {
                ObjectNode incomplete=valid.deepCopy();incomplete.withObject("previous_sop_run").withObject("projection").put("outcome","incomplete");accepts(command,incomplete);
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(command,bad,"intake completion");
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","waiting");rejects(command,bad,"intake terminal outcome");
            }
            if(source.equals("first_use_other_medication")) {
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("product_introduced",false);rejects(command,bad,"medication introduction");
            }
            ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(replyPrepared,bad,"prepared archive immutable");
            ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",PURCHASE,"sop_version","1","saved",valid);accepts(delivery,valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,bad,"delivery archive retained");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(delivery,bad,"delivery archive immutable");
        }
        for(String source:new String[]{TARGET,"consultation_negative_feedback","internet_hospital_referral"}) {
            ObjectNode valid=purchaseResult(source,binding,"price_inquiry");
            ObjectNode command=obj("action","reply","binding",binding,"sop_id",source,"sop_version","1","saved",null,
                    "context",obj("new_customer_message","这个贵吗"));
            rejects(command,valid,"source excluded: "+source);
        }
        firstUseIntroduction(binding);
        medicationCorrection(binding);
        java.nio.file.Path fixture=java.nio.file.Path.of(args.length>0?args[0]:"outputs/consultation-purchase-20261016/native-boundary.json");
        if(java.nio.file.Files.exists(fixture))nativeBoundary(fixture);
        System.out.println("PythonReceptionConsultationPurchaseContractCheck passed: three sources, current purchase requests, first-use introduction from completed intake, controls, blockers, immutable source facts, prepare and delivery archives.");
    }
    static ObjectNode introductionResult(ObjectNode binding,String value,String evidence,boolean history) {
        ObjectNode result=purchaseResult(PythonReception.SOP_ID,binding,"recommendation_intent");
        ObjectNode unused=obj("status","declined","value",value,"evidence",evidence,"source","current");
        ObjectNode previous=result.withObject("previous_sop_run");
        previous.withObject("projection").put("product_introduced",false).set("sales_facts",obj("used_before",unused));
        ObjectNode slots=obj();
        if(history)slots.set("product_history",obj("status","answered","value",value,"evidence",evidence,"source","current"));
        previous.withObject("projection").set("slots",slots);
        previous.set("analysis",obj("control","continue","updates",new ObjectNode[]{
                obj("field","used_before","status","declined","value",value,"evidence",evidence,"source","current")}));
        result.withObject("projection").put("stage","introduce_product").put("product_introduced",false).set("slots",slots.deepCopy());
        syncFacts(result);
        result.withObject("transition").put("reason","first_use_introduction");
        return result;
    }
    static ObjectNode introductionCommand(ObjectNode binding,ObjectNode result,String current) {
        ObjectNode saved=(ObjectNode)result.path("previous_sop_run").deepCopy();
        saved.withObject("binding").put("request_id","r1").put("through_seq",2);
        return obj("action","reply","binding",binding,"sop_id",PythonReception.SOP_ID,"sop_version","1","saved",saved,
                "context",obj("new_customer_message",current,"prior_messages",new ObjectNode[0]));
    }
    static void firstUseIntroduction(ObjectNode binding) throws Exception {
        ObjectNode valid=introductionResult(binding,"没用过恒古","没用过恒古",false);
        ObjectNode command=introductionCommand(binding,valid,"没用过恒古");
        accepts(command,valid);
        ObjectNode incomplete=valid.deepCopy();
        incomplete.withObject("previous_sop_run").withObject("projection").put("outcome","incomplete");accepts(command,incomplete);
        for(String value:new String[]{"从未服用过恒古","未使用过本品","还没有吃过恒古",
                "我以前从未服过恒古","我还没开始服用恒古","之前没有服过这个药"}) {
            ObjectNode explicit=introductionResult(binding,value,value,false);
            ObjectNode explicitCommand=introductionCommand(binding,explicit,value);accepts(explicitCommand,explicit);
            check(explicit.path("projection").path("sales_facts").path("used_before").path("value").asText().equals(value)
                    &&explicit.path("projection").path("sales_facts").path("used_before").path("evidence").asText().equals(value),
                    "explicit non-use retains the original customer quote: "+value);
            ObjectNode prepared=explicit.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=explicitCommand.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode replyPrepared=explicitCommand.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,explicit);
            accepts(obj("action","delivered","binding",binding,"sop_id",PURCHASE,"sop_version","1","saved",explicit),explicit);
        }
        for(String value:new String[]{"服用后没效果","没有效果","没服完这个药","还没有服用完恒古",
                "没用完恒古","没吃过几次恒古","没用多久恒古"}) {
            ObjectNode partial=introductionResult(binding,value,value,false);
            rejects(introductionCommand(binding,partial,value),partial,"partial use or no effect is not first use: "+value);
        }
        for(String value:new String[]{"没有","没","无","没有。","， 没有 。"}) {
            ObjectNode shortAnswer=introductionResult(binding,value,value,true);
            ObjectNode shortCommand=introductionCommand(binding,shortAnswer,value);accepts(shortCommand,shortAnswer);
            ObjectNode bad=shortAnswer.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("slots").remove("product_history");
            rejects(shortCommand,bad,"short non-use needs answered product history: "+value);
            for(String property:new String[]{"status","value","evidence"}) {
                bad=shortAnswer.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("slots")
                        .withObject("product_history").put(property,property.equals("status")?"unknown":"不一致");
                rejects(shortCommand,bad,"short non-use history must match "+property);
            }
        }
        ObjectNode prior=valid.deepCopy();prior.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                .withObject("used_before").put("source","prior:0");syncFacts(prior);
        prior.withObject("previous_sop_run").withObject("analysis").withArray("updates").removeAll();
        ObjectNode priorCommand=introductionCommand(binding,prior,"好的");priorCommand.withObject("context")
                .set("prior_messages",obj().arrayNode().add(obj("role","user","content","没用过恒古")));accepts(priorCommand,prior);
        for(String prefix:new String[]{"不想说","不方便说","不愿说","不愿回答","不想回答","不说",
                "不知道","不清楚","不确定","记不清","不记得","没印象","没有印象","不了解",
                "如果","假如","假设","可能","也许"}) {
            String text=prefix+"，没有用过恒古";
            ObjectNode bad=introductionResult(binding,text,text,true);
            rejects(introductionCommand(binding,bad,text),bad,"refusal, unknown or hypothetical non-use: "+prefix);
        }
        for(String status:new String[]{"answered","unknown","missing"}) {
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                    .withObject("used_before").put("status",status);syncFacts(bad);rejects(command,bad,"explicit non-use status: "+status);
        }
        for(String property:new String[]{"value","evidence"}) {
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                    .withObject("used_before").put(property,"");syncFacts(bad);rejects(command,bad,"non-use requires "+property);
        }
        ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                .withObject("used_before").put("value","没有用过这个产品");syncFacts(bad);rejects(command,bad,"non-use value must be quoted in evidence");
        bad=command.deepCopy();bad.withObject("context").put("new_customer_message","你好");rejects(bad,valid,"non-use needs customer quote");
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(command,bad,"non-use requires completed native intake");
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("phase","awaiting");rejects(command,bad,"non-use requires completed projected intake");
        for(String outcome:new String[]{"waiting","referral","unknown_diagnosis","preventive_care"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome",outcome);
            rejects(command,bad,"non-use respects intake outcome: "+outcome);
        }
        for(String source:new String[]{FIRST_USE,"first_use_other_medication"}) {
            ObjectNode other=valid.deepCopy();other.withObject("previous_sop_run").put("sop_id",source);
            other.withObject("transition").put("from_sop_id",source);
            ObjectNode otherCommand=introductionCommand(binding,other,"没用过恒古");otherCommand.put("sop_id",source);
            rejects(otherCommand,other,"automatic introduction only follows initial intake: "+source);
        }
        for(String blocker:new String[]{"safety_issue","defer_purchase"}) {
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts")
                    .set(blocker,obj("status","answered"));syncFacts(bad);rejects(command,bad,"non-use respects "+blocker);
        }
        for(String control:new String[]{"pause","stop","handoff"}) {
            for(String container:new String[]{"analysis","projection"}) {
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject(container).put("control",control);
                rejects(command,bad,"non-use respects "+container+" control: "+control);
            }
        }
        bad=valid.deepCopy();bad.withObject("transition").put("reason","consultation_purchase_requested");
        rejects(command,bad,"automatic introduction cannot claim customer purchase request");
        ObjectNode requested=purchaseResult(PythonReception.SOP_ID,binding,"price_inquiry");
        requested.withObject("previous_sop_run").withObject("projection").set("sales_facts",valid.path("projection").path("sales_facts").deepCopy());
        syncFacts(requested);
        ObjectNode requestCommand=introductionCommand(binding,requested,"这个贵吗");
        requestCommand.withObject("context").set("prior_messages",obj().arrayNode().add(obj("role","user","content","没用过恒古")));
        accepts(requestCommand,requested);
        requested.withObject("transition").put("reason","first_use_introduction");
        rejects(requestCommand,requested,"current purchase request keeps request reason");
        bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").withArray("updates")
                .add(obj("field","recommendation_intent","status","answered","source","current","value","编造","evidence","编造"));
        rejects(command,bad,"automatic reason cannot bypass claimed current request evidence");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        bad=valid.deepCopy();bad.withObject("transition").put("reason","consultation_purchase_requested");rejects(replyPrepared,bad,"prepared introduction reason immutable");
        ObjectNode delivered=obj("action","delivered","binding",binding,"sop_id",PURCHASE,"sop_version","1","saved",valid);accepts(delivered,valid);
    }
    static void nativeBoundary(java.nio.file.Path fixture) throws Exception {
        var document=ConcernAnalysisContext.JSON.readTree(java.nio.file.Files.readString(fixture));
        check(document.path("status").asText().equals("passed"),"native boundary fixture passed");
        java.util.Set<String> scenarios=new java.util.HashSet<>(),actions=new java.util.HashSet<>();
        int count=0;
        for(var row:document.path("rows")) {
            ObjectNode command=(ObjectNode)row.path("command"),result=(ObjectNode)row.path("result");
            try {accepts(command,result);}
            catch(Exception failure) {throw new AssertionError("native boundary rejected row "+count+" "+row.path("scenario").asText()+" "+command.path("action").asText(),failure);}
            scenarios.add(row.path("scenario").asText());actions.add(command.path("action").asText());count++;
        }
        check(count>=15,"native fixture includes full purchase and migration flows");
        check(scenarios.containsAll(java.util.Set.of("quote-gift-confirm","other-medication-introduction-to-quote","legacy-first-use-delivered-quote-to-objection")),"native migration scenarios included");
        check(actions.containsAll(java.util.Set.of("prepare","reply_prepared","delivered")),"native prepare/reply/delivery included");
        System.out.println("Native Python SOPEngine -> Java boundary passed: "+count+" envelopes from "+fixture);
    }
    static void medicationCorrection(ObjectNode binding) throws Exception {
        ObjectNode previous=envelope(PURCHASE,"purchase-run",binding);
        previous.withObject("run_state").put("phase","awaiting");
        previous.withObject("projection").put("phase","awaiting").put("outcome","waiting");
        ObjectNode facts=obj("used_before",obj("status","declined","value","没用过","evidence","没用过，在用贴膏"),
                "other_medication",obj("status","answered","value","在用贴膏","evidence","没用过，在用贴膏"));
        previous.withObject("projection").set("sales_facts",facts);
        ObjectNode result=envelope("first_use_other_medication","medication-run",binding);
        result.withObject("run_state").put("phase","awaiting");
        result.withObject("projection").set("sales_facts",facts.deepCopy());
        result.set("previous_sop_run",previous);
        result.set("transition",obj("from_sop_id",PURCHASE,"from_sop_version","1","from_sop_run_id","purchase-run",
                "to_sop_id","first_use_other_medication","to_sop_version","1","to_sop_run_id","medication-run","source_binding",binding,
                "reason","other_medication_confirmed"));
        ObjectNode command=obj("action","reply","binding",binding,"sop_id",PURCHASE,"sop_version","1","saved",null,
                "context",obj("new_customer_message","没用过，在用贴膏"));
        accepts(command,result);
        ObjectNode bad=command.deepCopy();bad.withObject("context").put("new_customer_message","你好");rejects(bad,result,"medication correction grounded");
        bad=result.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("control","pause");rejects(command,bad,"medication correction respects pause");
        bad=result.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("used_before").put("status","unknown");
        syncFacts(bad);rejects(command,bad,"medication correction requires non-use");
        ObjectNode prepared=result.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,result);
        ObjectNode delivered=obj("action","delivered","binding",binding,"sop_id","first_use_other_medication","sop_version","1","saved",result);
        accepts(delivered,result);
    }
}
