package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.lang.reflect.Method;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** Synthetic protocol checks: no model, business API, or production store. */
public final class PythonReceptionTransitionContractCheck {
    static final String TARGET="repurchase_positive_feedback";
    static final String FIRST_USE="first_use_recommendation";
    static ObjectNode envelope(String sop,String run,ObjectNode binding) {
        return obj("version",PythonReception.VERSION,"engine","agentscope.sop.SOPEngine","sdk_version","2.0.9",
                "binding",binding,"sop_id",sop,"sop_version","1","sop_run_id",run,
                "run_state",obj("id",run,"phase",sop.equals(TARGET)?"awaiting":"completed"),
                "projection",obj("phase",sop.equals(TARGET)?"awaiting":"completed","outcome",sop.equals(TARGET)?"waiting":"complete","control","continue"),"analysis",obj(),"reply_text","已为您说明套餐");
    }
    static ObjectNode result(ObjectNode binding) {
        ObjectNode facts=obj();
        for(String field:new String[]{"used_before","positive_feedback","repurchase_intent"})
            facts.set(field,obj("status","answered","value","使用过效果好想复购","evidence","使用过效果好想复购","source","current"));
        ObjectNode previous=envelope("first_consultation","first-run",binding);
        previous.withObject("projection").set("sales_facts",facts);
        ObjectNode result=envelope(TARGET,"repurchase-run",binding);
        result.withObject("projection").set("sales_facts",facts.deepCopy());
        result.set("previous_sop_run",previous);
        result.set("transition",obj("from_sop_id","first_consultation","from_sop_version","1","from_sop_run_id","first-run",
                "to_sop_id",TARGET,"to_sop_version","1","to_sop_run_id","repurchase-run","source_binding",binding));
        return result;
    }
    static ObjectNode firstUseResult(ObjectNode binding) {
        ObjectNode result=result(binding);
        result.put("sop_id",FIRST_USE).put("sop_run_id","first-use-run");
        result.withObject("run_state").put("id","first-use-run");
        ObjectNode facts=obj("used_before",obj("status","declined","value","没有用过","evidence","没有用过，推荐用药","source","current"),
                "recommendation_intent",obj("status","answered","value","推荐用药","evidence","没有用过，推荐用药","source","current"));
        result.withObject("previous_sop_run").withObject("projection").set("sales_facts",facts);
        result.withObject("projection").set("sales_facts",facts.deepCopy());
        result.withObject("transition").put("to_sop_id",FIRST_USE).put("to_sop_run_id","first-use-run");
        return result;
    }
    static void repurchaseFollowupContracts(ObjectNode binding) throws Exception {
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1",
                "context",obj("new_customer_message","使用过效果好想复购","prior_messages",new ObjectNode[0]));
        ObjectNode followup=result(binding);
        followup.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").remove(java.util.List.of("positive_feedback","repurchase_intent"));
        followup.withObject("projection").set("sales_facts",followup.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
        accepts(command,followup);
        for(String blocker:new String[]{"negative_feedback","safety_issue","defer_purchase"}) {
            ObjectNode invalid=followup.deepCopy();
            invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").set(blocker,obj("status","answered"));
            invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
            rejects(command,invalid,"followup blocks "+blocker);
        }
        ObjectNode negative=negativeResult(TARGET,binding);
        negative.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");
        negative.withObject("previous_sop_run").withObject("projection").put("phase","awaiting").put("outcome","negative_feedback").put("stage","negative_feedback");
        command.put("sop_id",TARGET).withObject("context").put("new_customer_message","用过但没有改善");
        accepts(command,negative);
        negative.withObject("previous_sop_run").withObject("projection").put("stage","offer_package");
        rejects(command,negative,"negative transition requires feedback stage");
    }

    static void firstUseContracts(ObjectNode binding) throws Exception {
        ObjectNode saved=envelope("first_consultation","first-run",obj("scope","synthetic","conversation_id","c","request_id","r1","through_seq",2));
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",saved,
                "context",obj("new_customer_message","没有用过，推荐用药","prior_messages",new ObjectNode[0]));
        ObjectNode valid=firstUseResult(binding);accepts(command,valid);
        ObjectNode initial=command.deepCopy();initial.putNull("saved");accepts(initial,valid);
        ObjectNode incomplete=valid.deepCopy();incomplete.withObject("previous_sop_run").withObject("projection").put("outcome","incomplete");accepts(command,incomplete);
        for(String field:new String[]{"used_before","recommendation_intent"}) {
            ObjectNode invalid=valid.deepCopy();
            invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("status","unknown");
            invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
            rejects(command,invalid,"first use requires "+field);
        }
        ObjectNode invalid=valid.deepCopy();
        invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("used_before").put("status","answered");
        invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
        rejects(command,invalid,"first use requires explicit non-use");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(command,invalid,"first use waits for intake completion");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").put("control","pause");rejects(command,invalid,"first use respects pause");
        ObjectNode invented=command.deepCopy();invented.withObject("context").put("new_customer_message","你好");rejects(invented,valid,"first use needs customer quote");
        ObjectNode wrongSource=command.deepCopy();wrongSource.put("sop_id",TARGET);rejects(wrongSource,valid,"first use only follows intake");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(replyPrepared,invalid,"first use preparation archive immutable");
        ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",FIRST_USE,"sop_version","1","saved",valid);accepts(delivery,valid);
        invalid=valid.deepCopy();invalid.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,invalid,"first use delivery archive retained");
    }
    static ObjectNode negativeResult(String source,ObjectNode binding) {
        ObjectNode result=result(binding);
        result.put("sop_id","consultation_negative_feedback").put("sop_run_id","consultation-run");
        result.withObject("run_state").put("id","consultation-run");
        ObjectNode previous=result.withObject("previous_sop_run");
        previous.put("sop_id",source);
        previous.withObject("run_state").put("phase","completed");
        previous.withObject("projection").put("phase","completed").put("outcome","complete");
        ObjectNode facts=obj();
        for(String field:new String[]{"used_before","negative_feedback"})
            facts.set(field,obj("status","answered","value","用过但没有改善","evidence","用过但没有改善","source","current"));
        previous.withObject("projection").set("sales_facts",facts);
        result.withObject("projection").set("sales_facts",facts.deepCopy());
        result.withObject("transition").put("from_sop_id",source).put("to_sop_id","consultation_negative_feedback")
                .put("to_sop_run_id","consultation-run").put("reason","negative_feedback_confirmed");
        return result;
    }
    static void negativeContracts(ObjectNode binding) throws Exception {
        for(String source:new String[]{"first_consultation"}) {
            ObjectNode saved=envelope(source,"first-run",obj("scope","synthetic","conversation_id","c","request_id","r1","through_seq",2));
            saved.withObject("run_state").put("phase","awaiting");
            ObjectNode command=obj("action","reply","binding",binding,"sop_id",source,"sop_version","1","saved",saved,
                    "context",obj("new_customer_message","用过但没有改善","prior_messages",new ObjectNode[0]));
            ObjectNode valid=negativeResult(source,binding);accepts(command,valid);
            ObjectNode incomplete=valid.deepCopy();incomplete.withObject("previous_sop_run").withObject("projection").put("outcome","incomplete");accepts(command,incomplete);
            for(String phase:new String[]{"awaiting","active","paused",""}) {
                ObjectNode unfinished=valid.deepCopy();unfinished.withObject("previous_sop_run").withObject("run_state").put("phase",phase);
                rejects(command,unfinished,"negative waits for intake run completion: "+phase);
                unfinished=valid.deepCopy();unfinished.withObject("previous_sop_run").withObject("projection").put("phase",phase);
                rejects(command,unfinished,"negative waits for intake projection completion: "+phase);
            }
            ObjectNode missingPhase=valid.deepCopy();missingPhase.withObject("previous_sop_run").withObject("projection").remove("phase");
            rejects(command,missingPhase,"negative rejects missing intake phase");
            for(String outcome:new String[]{"waiting","unknown",""}) {
                ObjectNode unfinished=valid.deepCopy();unfinished.withObject("previous_sop_run").withObject("projection").put("outcome",outcome);
                rejects(command,unfinished,"negative requires ended intake outcome: "+outcome);
            }
            for(String forbiddenSource:new String[]{FIRST_USE}) {
                ObjectNode otherCommand=command.deepCopy();otherCommand.put("sop_id",forbiddenSource);
                otherCommand.withObject("saved").put("sop_id",forbiddenSource);
                rejects(otherCommand,negativeResult(forbiddenSource,binding),"negative only follows first consultation");
            }
            ObjectNode wrongVersion=command.deepCopy();wrongVersion.put("sop_version","2");
            rejects(wrongVersion,valid,"negative requires intake version one");
            ObjectNode initial=command.deepCopy();initial.putNull("saved");accepts(initial,valid);
            for(String control:new String[]{"pause","stop","handoff"}) {
                ObjectNode invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").put("control",control);
                rejects(command,invalid,"negative transition respects "+control);
            }
            for(String field:new String[]{"used_before","negative_feedback"}) {
                ObjectNode invalid=valid.deepCopy();
                invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("status","unknown");
                invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
                rejects(command,invalid,"negative transition requires "+field);
            }
            ObjectNode invalid=valid.deepCopy();invalid.withObject("transition").put("reason","positive_feedback");rejects(command,invalid,"negative reason");
            invalid=valid.deepCopy();invalid.withObject("previous_sop_run").put("sop_id","another_sop");rejects(command,invalid,"negative source identity");
            invalid=valid.deepCopy();invalid.put("sop_run_id","first-run").withObject("run_state").put("id","first-run");rejects(command,invalid,"negative run identity is new");
            ObjectNode invented=command.deepCopy();invented.withObject("context").put("new_customer_message","你好");rejects(invented,valid,"negative evidence comes from customer");
            ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
            invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(replyPrepared,invalid,"prepared negative source phase immutable");
            ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id","consultation_negative_feedback","sop_version","1","saved",valid);accepts(delivery,valid);
            invalid=valid.deepCopy();invalid.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,invalid,"negative archive retained");
            ObjectNode customer=obj();
            Method remember=HarnessServer.class.getDeclaredMethod("rememberReceptionRun",ObjectNode.class,ObjectNode.class);remember.setAccessible(true);
            remember.invoke(null,customer,saved);remember.invoke(null,customer,valid);
            check(customer.path("reception_sop_runs").path("c").path("first-run").path("run_state").path("phase").asText().equals("completed"),"completed source phase preserved");
            check(customer.path("reception_sop_runs").path("c").path("first-run").equals(valid.path("previous_sop_run")),"negative source archive preserved");
            check(customer.path("reception_runs").path("c").path("sop_run_id").asText().equals("consultation-run"),"negative run becomes active");
        }
        for(String legacySource:new String[]{"first_consultation",TARGET,FIRST_USE}) {
            ObjectNode legacy=negativeResult(legacySource,binding);
            legacy.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");
            legacy.withObject("previous_sop_run").withObject("projection").put("phase","awaiting").put("outcome","waiting");
            for(String action:new String[]{"reply","prepare","delivered"}) {
                ObjectNode legacyResult=legacy.deepCopy();
                if(action.equals("prepare"))legacyResult.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
                ObjectNode resume=obj("action",action,"binding",binding,"sop_id","consultation_negative_feedback","sop_version","1","saved",legacy);
                accepts(resume,legacyResult);
            }
            ObjectNode prepared=legacy.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode resumePrepared=obj("action","reply_prepared","binding",binding,"sop_id","consultation_negative_feedback","sop_version","1","saved",legacy,"prepared",prepared);
            accepts(resumePrepared,legacy);
        }
    }
    static void accepts(ObjectNode command,ObjectNode result) throws Exception {
        new PythonReception(ignored->result.deepCopy()).run(command);
    }
    static void medicationPurchaseContracts(ObjectNode binding) throws Exception {
        String medication="first_use_other_medication";
        ObjectNode saved=envelope(medication,"medication-run",obj("scope","synthetic","conversation_id","c","request_id","r1","through_seq",2));
        saved.withObject("projection").put("product_introduced",true);
        ObjectNode command=obj("action","reply","binding",binding,"sop_id",medication,"sop_version","1","saved",saved,
                "context",obj("new_customer_message","1个疗程，给我链接","prior_messages",new ObjectNode[]{obj("role","user","content","没用过，在用其他药")}));
        ObjectNode facts=obj("used_before",obj("status","declined","value","没用过","evidence","没用过","source","prior:0"),
                "other_medication",obj("status","answered","value","在用其他药","evidence","在用其他药","source","prior:0"));
        ObjectNode choice=obj("field","package_choice","status","answered","value","1个疗程","evidence","1个疗程","source","current");
        ObjectNode link=obj("field","request_link","status","answered","value","给我链接","evidence","给我链接","source","current");
        ObjectNode previous=envelope(medication,"medication-run",binding);
        previous.withObject("run_state").put("phase","awaiting");
        previous.withObject("projection").put("phase","awaiting").put("outcome","wait_customer").put("product_introduced",true).set("sales_facts",facts);
        previous.set("analysis",obj("control","purchase","updates",new ObjectNode[]{choice,link}));
        ObjectNode valid=envelope(FIRST_USE,"purchase-run",binding);
        valid.withObject("run_state").put("phase","awaiting");
        valid.withObject("projection").put("stage","send_entry").set("sales_facts",facts.deepCopy());
        valid.withObject("projection").set("package",obj("id","bottles_6","bottles",6,"courses",1));
        valid.set("previous_sop_run",previous);
        valid.set("transition",obj("from_sop_id",medication,"from_sop_version","1","from_sop_run_id","medication-run",
                "to_sop_id",FIRST_USE,"to_sop_version","1","to_sop_run_id","purchase-run","source_binding",binding,
                "reason","other_medication_purchase_requested"));
        accepts(command,valid);
        for(String field:new String[]{"used_before","other_medication"}) {
            ObjectNode invalidFact=valid.deepCopy();invalidFact.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("status","unknown");
            invalidFact.withObject("projection").set("sales_facts",invalidFact.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
            rejects(command,invalidFact,"medication purchase requires "+field);
        }
        ObjectNode invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").put("product_introduced",false);rejects(command,invalid,"medication introduction delivery required");
        ObjectNode undelivered=command.deepCopy();undelivered.withObject("saved").withObject("projection").put("product_introduced",false);rejects(undelivered,valid,"saved introduction delivery required");
        for(String field:new String[]{"package_choice","request_link"}) {
            for(String mutation:new String[]{"prior","declined","invented","missing"}) {
                invalid=valid.deepCopy();var updates=invalid.withObject("previous_sop_run").withObject("analysis").withArray("updates");
                int index=field.equals("package_choice")?0:1;ObjectNode update=(ObjectNode)updates.get(index);
                if(mutation.equals("missing"))updates.remove(index);
                else if(mutation.equals("prior"))update.put("source","prior:0");
                else if(mutation.equals("declined"))update.put("status","declined");
                else update.put("value","编造").put("evidence","编造");
                rejects(command,invalid,"medication purchase requires current evidence: "+field+" "+mutation);
            }
        }
        for(String blocker:new String[]{"safety_issue","defer_purchase"}) {
            invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").set(blocker,obj("status","answered"));
            invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
            rejects(command,invalid,"medication purchase respects "+blocker);
        }
        for(String control:new String[]{"pause","stop","handoff"}) {
            invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("analysis").put("control",control);rejects(command,invalid,"medication analysis control "+control);
        }
        invalid=valid.deepCopy();invalid.withObject("projection").put("stage","offer_package");rejects(command,invalid,"medication direct link stage");
        invalid=valid.deepCopy();invalid.withObject("projection").set("package",obj("id","bottles_12","bottles",12,"courses",2));rejects(command,invalid,"medication package matches explicit current quantity");
        invalid=valid.deepCopy();invalid.withObject("projection").putNull("package");rejects(command,invalid,"medication package required");
        invalid=valid.deepCopy();invalid.withObject("transition").put("reason","first_use_requested");rejects(command,invalid,"medication purchase reason");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",FIRST_USE,"sop_version","1","saved",valid);accepts(delivery,valid);
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(delivery,invalid,"medication archive preserved on delivery");
        ObjectNode customer=obj();Method remember=HarnessServer.class.getDeclaredMethod("rememberReceptionRun",ObjectNode.class,ObjectNode.class);remember.setAccessible(true);
        remember.invoke(null,customer,saved);remember.invoke(null,customer,valid);
        check(customer.path("reception_sop_runs").path("c").size()==2,"medication and purchase independent run history");
        check(customer.path("reception_sop_runs").path("c").path("medication-run").equals(previous),"original medication evidence preserved");
        check(customer.path("reception_runs").path("c").path("sop_run_id").asText().equals("purchase-run"),"medication purchase becomes active run");
    }
    static void rejects(ObjectNode command,ObjectNode result,String reason) throws Exception {
        try {accepts(command,result);throw new AssertionError("accepted invalid transition: "+reason);}
        catch(IOException expected) {check(expected.getMessage().contains("mismatch"),reason);}
    }
    static void recordedMedicationPurchaseContracts(String path) throws Exception {
        var recording=ConcernAnalysisContext.JSON.readTree(java.nio.file.Files.readString(java.nio.file.Path.of(path)));
        check(recording.path("status").asText().equals("passed"),"recorded model replay completed successfully");
        var rows=recording.path("rows");
        check(rows.isArray()&&rows.size()>=2,"recorded model replay has two complete turns");
        ObjectNode saved=(ObjectNode)rows.get(0).path("delivered");
        ObjectNode prepared=(ObjectNode)rows.get(1).path("prepared");
        ObjectNode result=(ObjectNode)rows.get(1).path("result");
        check(saved.path("sop_id").asText().equals("first_use_other_medication"),"recorded source medication SOP");
        check(result.path("sop_id").asText().equals(FIRST_USE),"recorded target purchase SOP");
        ObjectNode context=obj("new_customer_message",rows.get(1).path("customer").asText(),"prior_messages",new ObjectNode[]{
                obj("role","user","content",rows.get(0).path("customer").asText()),
                obj("role","assistant","content",rows.get(0).path("reply").asText())});
        ObjectNode command=obj("action","prepare","binding",result.path("binding"),"sop_id",saved.path("sop_id").asText(),
                "sop_version",saved.path("sop_version").asText(),"saved",saved,"has_customer_message",true,"context",context);
        accepts(command,prepared);
        command.put("action","reply_prepared").set("prepared",prepared);
        accepts(command,result);
        System.out.println("Recorded medication purchase Java boundary passed: "+path);
    }
    public static void main(String[] args) throws Exception {
        ObjectNode binding=obj("scope","synthetic","conversation_id","c","request_id","r2","through_seq",4);
        ObjectNode saved=envelope("first_consultation","first-run",obj("scope","synthetic","conversation_id","c","request_id","r1","through_seq",2));
        ObjectNode command=obj("action","reply","binding",binding,"sop_id","first_consultation","sop_version","1","saved",saved,
                "context",obj("new_customer_message","使用过效果好想复购","prior_messages",new ObjectNode[0]));
        ObjectNode valid=result(binding);accepts(command,valid);
        ObjectNode initial=command.deepCopy();initial.putNull("saved");accepts(initial,valid);
        ObjectNode invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("run_state").put("phase","awaiting");rejects(command,invalid,"unfinished intake");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").put("control","pause");rejects(command,invalid,"paused intake");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").put("outcome","waiting");rejects(command,invalid,"waiting intake");
        invalid=valid.deepCopy();invalid.withObject("transition").put("from_sop_run_id","other");rejects(command,invalid,"source run mismatch");
        invalid=valid.deepCopy();invalid.withObject("transition").withObject("source_binding").put("through_seq",3);rejects(command,invalid,"source watermark mismatch");
        invalid=valid.deepCopy();invalid.put("sop_id","another_sop");rejects(command,invalid,"arbitrary SOP");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("positive_feedback").put("status","unknown");
        invalid.withObject("projection").set("sales_facts",invalid.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());accepts(command,invalid);
        ObjectNode wrongSaved=command.deepCopy();wrongSaved.withObject("saved").put("sop_run_id","other");rejects(wrongSaved,valid,"saved source identity");
        ObjectNode invented=command.deepCopy();invented.withObject("context").put("new_customer_message","你好");rejects(invented,valid,"facts need customer quote");
        ObjectNode historical=command.deepCopy();historical.withObject("context").put("new_customer_message","是的").set("prior_messages",obj("items",new ObjectNode[0]).withArray("items").add(obj("role","user","content","使用过效果好想复购")));accepts(historical,valid);
        ObjectNode assistantOnly=historical.deepCopy();((ObjectNode)assistantOnly.path("context").path("prior_messages").get(0)).put("role","assistant");rejects(assistantOnly,valid,"assistant is not evidence");
        ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
        ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
        ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(replyPrepared,invalid,"prepared archive is immutable");
        ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",TARGET,"sop_version","1","saved",valid);accepts(delivery,valid);
        invalid=valid.deepCopy();invalid.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,invalid,"delivery cannot discard archive binding");
        invalid=valid.deepCopy();invalid.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(delivery,invalid,"delivery cannot replace archive");
        ObjectNode customer=obj();
        Method remember=HarnessServer.class.getDeclaredMethod("rememberReceptionRun",ObjectNode.class,ObjectNode.class);remember.setAccessible(true);
        remember.invoke(null,customer,saved);remember.invoke(null,customer,valid);
        check(customer.path("reception_runs").path("c").path("sop_run_id").asText().equals("repurchase-run"),"active run advances");
        check(customer.path("reception_sop_runs").path("c").size()==2,"two independent run records");
        check(customer.path("reception_sop_runs").path("c").path("first-run").equals(valid.path("previous_sop_run")),"completed source preserved");
        ObjectNode archive=customer.path("reception_sop_runs").path("c").path("first-run").deepCopy();
        remember.invoke(null,customer,valid);
        check(customer.path("reception_sop_runs").path("c").path("first-run").equals(archive),"delivery does not overwrite source archive");
        repurchaseFollowupContracts(binding);
        firstUseContracts(binding);
        medicationPurchaseContracts(binding);
        negativeContracts(binding);
        if(args.length>0)recordedMedicationPurchaseContracts(args[0]);
        System.out.println("PythonReceptionTransitionContractCheck passed: medication purchase with delivered introduction and current quantity/link evidence, first-use recommendation transitions, negative feedback only after completed intake, legacy negative run continuation, source phase preservation, original customer evidence, prepare/reply continuity, delivery preservation, independent run history and rejection fences.");
    }
}
