package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.List;

/** Pure fixtures only: no server, model, business request, or persisted customer mutation. */
public final class WorkSummaryContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final String REQUEST="sop-visible-1-d0c553ae68a04447b8383ad41a02bd7c";
    private static int checks;
    private static void check(boolean ok,String name){checks++;if(!ok)throw new AssertionError(name);}
    private static ObjectNode task(ObjectNode c){return (ObjectNode)c.path("jobs").path(REQUEST);}
    private static JsonNode decision(JsonNode result,String id){for(JsonNode d:result.path("decisions"))if(d.path("id").asText().equals(id))return d;throw new AssertionError(id);}
    private static ObjectNode fixture()throws Exception {
        // Retains the observed 414/412 outputs. Profile/target/scope identities below are isolated fixture values.
        ObjectNode c=(ObjectNode)JSON.readTree("""
                {"customer_id":"414","conversation_id":"412","customer_profile_id":"fixture-profile","enterprise_id":"fixture-enterprise",
                 "account_id":"fixture-account","scope":"fixture-scope","control_version":1,"business_control_version":1,
                 "last_message_seq":1,"reception_mode":"ai","business_reception_mode":"ai","jobs":{}}
                """);
        c.put("last_job",REQUEST);
        ObjectNode t=(ObjectNode)JSON.readTree("""
                {"text":"这个药多少钱？","phase":"processing","through_seq":1,"control_version":1,"business_control_version":1,
                 "analysis_persistence_status":"pending","purchase_intent_status":"completed","concern_status":"completed",
                 "round_score_status":"completed","emotion_status":"completed","basic_info_status":"completed",
                 "analysis_binding":{"customer_id":"414","conversation_id":"412","profile_id":"fixture-profile","enterprise_id":"fixture-enterprise",
                   "account_id":"fixture-account","scope_key":"business-fixture-scope","through_message_key":"fixture-message-1",
                   "through_message_seq":1,"control_version":1,"business_control_version":1,"profile_version":4,"analysis_revision":0,"target_id":"fixture-target"},
                 "analysis_score_snapshot":{"target":{"repurchase_target_id":"fixture-target","products":[{"name":"恒古骨伤愈合剂","specification":"25ml/瓶","price":89}]}},
                 "purchase_intent_analysis":{"category":"consultation","purchase_intent_score":20,"evidence":"这个药多少钱？"},
                 "concern_analysis":{"intent":{"text":"询价","evidence":"这个药多少钱？"},"concerns":[],"ai_action_suggestion":{"text":"根据真实商品资料回答价格。","material_keys":["target-products"]}},
                 "round_score_result":{"previous_score":0,"current_round_score":61,"current_stage":"LV4",
                   "score_changes":[{"name":"主动问价","points":30}],"upgrade_assessment":{"matched_level":"LV4","floor":61},
                   "analysis":{"behaviors":[{"name":"主动问价","evidence":[{"message_key":"fixture-message-1","quote":"这个药多少钱？"}]}]}},
                 "emotion_analysis":{"emotion_summary":{"text":null,"evidence":null},"confidence":0},
                 "basic_info_analysis":{"address":null,"gender":null,"phone":null,"diseases":[]}}
                """);
        t.put("request_id",REQUEST);
        ObjectNode b=(ObjectNode)t.path("analysis_binding");b.put("request_id",REQUEST);
        t.set("basic_info_binding",b.deepCopy());t.set("purchase_intent_binding",b.deepCopy());t.set("round_score_binding",b.deepCopy());
        ((ObjectNode)t.path("round_score_result")).set("binding",b.deepCopy());
        ((ObjectNode)t.path("concern_analysis")).set("binding",b.deepCopy());
        for(String field:new String[]{"purchase_intent_analysis","emotion_analysis","basic_info_analysis"})((ObjectNode)t.path(field)).put("request_id",REQUEST);
        c.withObject("jobs").set(REQUEST,t);return c;
    }
    private static ObjectNode current(ObjectNode c) {
        ObjectNode result=JSON.createObjectNode().put("customer_id",c.path("customer_id").asText())
                .put("conversation_id",c.path("conversation_id").asText()).put("profile_id",c.path("customer_profile_id").asText())
                .put("target_id","fixture-target");
        result.set("control_version",c.path("control_version"));result.set("last_message_seq",c.path("last_message_seq"));
        result.put("target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(task(c).path("analysis_score_snapshot").path("target"))));
        return result;
    }
    public static void main(String[] args)throws Exception {
        if(args.length>0){checkSavedSamples(args[0],args.length>1?args[1]:null);return;}
        ObjectNode c=fixture(),current=current(c),before=c.deepCopy(),contextBefore=current.deepCopy();
        JsonNode result=WorkSummary.project(c,current);
        check(result.isObject(),"same-round results visible before persistence");
        check(result.path("decisions").size()==5,"five independently reported decisions");
        check(result.path("intent").asText().equals("询价"),"saved intent used");
        check(decision(result,"purchase_intent").path("conclusion").asText().contains("20"),"recorded intent index 20");
        check(decision(result,"round_score").path("change").asText().equals("0 → 61（主动问价 +30；LV4 下限 61）"),"414 behavior 30 and level floor 61 explained separately");
        check(decision(result,"round_score").path("rule").asText().contains("积分与意向指数分别计算"),"two metrics remain distinct");
        check(decision(result,"emotion").path("conclusion").asText().equals("本轮情绪未形成有效结论"),"historical null emotion never rewritten as calm");
        check(decision(result,"concern").path("conclusion").asText().equals("本轮未识别到具体顾虑"),"empty concerns mean none identified this turn");
        check(result.path("summary").asText().contains("这个药多少钱？")&&!result.path("summary").asText().contains("所以"),"summary quotes evidence without fabricated reply causality");
        check(result.path("summary").asText().codePointCount(0,result.path("summary").asText().length())<160,"short summary");
        check(result.path("persistence_status").asText().equals("pending")&&result.path("delivery_status").asText().equals("pending"),"generation is neither saved nor delivered");
        check(result.path("action_suggestion").asText().equals("根据真实商品资料回答价格。"),"recorded sales suggestion projected");
        check(c.equals(before)&&current.equals(contextBefore),"projection never mutates task or context");
        ObjectNode runtime=RuntimeProgress.snapshot(c);
        check(runtime.path("working_summary").path("decisions").size()==5,"local runtime projection has current partial decisions before a business read");
        check(!runtime.toString().contains("analysis_source"),"runtime cache excludes original prompts and model metadata");
        check(c.equals(before),"runtime snapshot does not change the original customer");
        check(!result.toString().contains("fixture-enterprise")&&!result.has("analysis_source")&&result.path("reply_text").isNull(),"only whitelisted summary fields leave backend");

        for(String field:new String[]{"customer_id","conversation_id","customer_profile_id","enterprise_id","account_id","scope"}) {
            ObjectNode changed=c.deepCopy();changed.put(field,"other");
            check(WorkSummary.project(changed,current).isNull(),field+" identity invalidation");
        }
        for(String field:new String[]{"control_version","business_control_version"}) {
            ObjectNode changed=c.deepCopy();changed.put(field,2);
            check(WorkSummary.project(changed,current).isNull(),field+" reception invalidation");
        }
        ObjectNode changed=c.deepCopy();changed.put("last_message_seq",2);
        check(WorkSummary.project(changed,current).isNull(),"new local message invalidates previous round");
        ObjectNode newContext=current.deepCopy();newContext.put("last_message_seq",2);
        check(WorkSummary.project(c,newContext).isNull(),"same-batch upstream newer message invalidates previous round");
        changed=c.deepCopy();changed.put("last_job","new-request");
        check(WorkSummary.project(changed,current).isNull(),"new request hides out-of-order old result");
        changed=c.deepCopy();task(changed).put("phase","cancelled");
        check(WorkSummary.project(changed,current).isNull(),"cancelled result hidden");
        newContext=current.deepCopy();newContext.put("target_id","other-target");
        check(WorkSummary.project(c,newContext).isNull(),"changed live target invalidates result");
        newContext=current.deepCopy();newContext.put("target_hash","changed-products");
        check(WorkSummary.project(c,newContext).isNull(),"same target changed products invalidates result");
        changed=c.deepCopy();((ObjectNode)task(changed).path("round_score_binding")).put("request_id","old-request");
        check(WorkSummary.project(changed,current).isNull(),"late different-round scoring binding rejected");
        changed=c.deepCopy();((ObjectNode)task(changed).path("purchase_intent_analysis")).put("request_id","old-request");
        check(WorkSummary.project(changed,current).isNull(),"late result identity rejected");
        changed=c.deepCopy();((ObjectNode)task(changed).path("basic_info_binding")).put("profile_version",3);
        ((ObjectNode)task(changed).path("analysis_binding")).put("through_message_seq",1L);
        check(WorkSummary.project(changed,current).isObject(),"natural profile writes and numeric node widths do not invalidate original round");
        changed=c.deepCopy();((ObjectNode)task(changed).path("analysis_binding")).remove("target_id");
        check(WorkSummary.project(changed,current).path("binding").path("target_id").asText().equals("fixture-target"),"legacy binding target comes only from same-round frozen target");
        check(!task(changed).path("analysis_binding").has("target_id"),"legacy target projection does not alter original task");
        changed=c.deepCopy();task(changed).put("phase","review").put("analysis_persistence_status","failed");
        result=WorkSummary.project(changed,current);
        check(result.path("persistence_status").asText().equals("failed")&&decision(result,"round_score").hasNonNull("conclusion"),"failed persistence retains generated results");

        changed=c.deepCopy();task(changed).put("phase","visible");
        result=WorkSummary.project(changed,current);
        check(!result.path("delivery_status").asText().equals("confirmed"),"visible phase without receipt never means delivered");
        task(changed).putObject("sync_receipt").put("status","visible").put("message_id","fixture-reply").put("conversation_id","412").put("seq",2);
        changed.put("last_message_seq",2);newContext=current.deepCopy();newContext.put("last_message_seq",2);
        result=WorkSummary.project(changed,newContext);
        check(result.path("delivery_status").asText().equals("confirmed"),"original result survives its own confirmed AI reply");
        ((ObjectNode)task(changed).path("sync_receipt")).put("conversation_id","other");
        check(WorkSummary.project(changed,newContext).isNull(),"foreign receipt cannot preserve result through new message");
        changed=c.deepCopy();task(changed).put("phase","suggested");changed.put("reception_mode","human");
        check(WorkSummary.project(changed,current).path("delivery_status").asText().equals("not_sent"),"human sales suggestion never auto-sent");
        changed=c.deepCopy();task(changed).put("analysis_persistence_status","saved");
        check(WorkSummary.project(changed,current).path("persistence_status").asText().equals("pending"),"saved label needs saved receipt");
        ObjectNode saved=task(changed).putObject("analysis_writeback_receipt").put("persistence_status","saved");
        for(String field:new String[]{"customer_id","conversation_id","profile_id","request_id","through_message_key","through_message_seq"})saved.set(field,task(changed).path("analysis_binding").path(field));
        check(WorkSummary.project(changed,current).path("persistence_status").asText().equals("saved"),"saved receipt confirms persistence");
        saved.putObject("upstream_receipt").put("analysis_revision",1);newContext=current.deepCopy();newContext.put("analysis_revision",1);
        check(WorkSummary.project(changed,newContext).path("binding").path("analysis_revision").asInt()==1,"saved output uses confirmed revision instead of original input revision");
        newContext.put("analysis_revision",2);
        check(WorkSummary.project(changed,newContext).isNull(),"newer analysis revision hides superseded results");
        saved.put("request_id","different-request");
        check(!WorkSummary.project(changed,current).path("persistence_status").asText().equals("saved"),"foreign receipt cannot confirm persistence");

        changed=c.deepCopy();ObjectNode t=task(changed);
        t.remove(java.util.List.of("purchase_intent_analysis","concern_analysis","round_score_result","emotion_analysis","basic_info_analysis"));
        t.put("purchase_intent_status","running").put("concern_status","pending").put("round_score_status","pending").put("emotion_status","pending").put("basic_info_status","pending");
        result=WorkSummary.project(changed,current);
        check(result.path("intent").isNull()&&result.path("action_suggestion").isNull(),"not-yet-produced conclusions absent");
        check(decision(result,"purchase_intent").path("status").asText().equals("running"),"actual running status");
        check(result.path("summary").asText().equals("正在处理本轮客户消息，分析结果生成后更新。"),"empty results show real processing state");
        t.put("phase","review").put("purchase_intent_status","failed");result=WorkSummary.project(changed,current);
        check(decision(result,"purchase_intent").path("status").asText().equals("failed")&&decision(result,"round_score").path("status").asText().equals("not_recorded"),"failed stage differs from unrecorded later stage");
        changed=c.deepCopy();((ObjectNode)task(changed).path("purchase_intent_analysis")).put("evidence","客户已经明确要买");
        result=WorkSummary.project(changed,current);
        check(decision(result,"purchase_intent").path("conclusion").isNull(),"unsupported quote cannot produce sales conclusion");
        checkNaturalNarratives();
        checkRuntimeProjection();
        checkReceptionProjection();
        System.out.println("WorkSummaryContractCheck: "+checks+" isolated checks passed");
    }

    private static JsonNode step(JsonNode result,String id) {
        for(JsonNode step:result.path("runtime_steps"))if(step.path("id").asText().equals(id))return step;
        throw new AssertionError(id);
    }
    private static ObjectNode event(ObjectNode c,String type,int sequence) {
        ObjectNode event=JSON.createObjectNode().put("id","event-"+sequence).put("seq",sequence).put("type",type).put("source","host")
                .put("customer_id",WorkSummary.scopeKey(c)).put("conversation_id",c.path("conversation_id").asText()).put("request_id",REQUEST)
                .put("created_at",java.time.Instant.parse("2026-10-19T11:00:00Z").plusSeconds(sequence).toString());
        event.putObject("payload");return event;
    }
    private static ObjectNode savedReceipt(ObjectNode c) {
        ObjectNode t=task(c);t.put("analysis_persistence_status","saved");
        ObjectNode receipt=t.putObject("analysis_writeback_receipt").put("persistence_status","saved");
        for(String field:List.of("customer_id","conversation_id","profile_id","request_id","through_message_key","through_message_seq","target_id"))
            receipt.set(field,t.path("analysis_binding").path(field).deepCopy());
        return receipt;
    }
    private static ObjectNode savedEvent(ObjectNode c,int sequence) {
        ObjectNode result=event(c,"FULL_ANALYSIS_BUSINESS_SAVED",sequence);
        ((ObjectNode)result.path("payload")).set("receipt",savedReceipt(c).deepCopy());return result;
    }
    private static ObjectNode deliveredEvent(ObjectNode c,int sequence) {
        task(c).put("phase","visible").put("reply_text","这是原轮次生成的回复。");
        task(c).putObject("sync_receipt").put("status","visible").put("conversation_id","412").put("message_id","fixture-reply").put("seq",2);
        c.put("last_message_seq",2);
        ObjectNode result=event(c,"BUSINESS_REPLY_SYNCED",sequence);
        ((ObjectNode)result.path("payload")).put("message_id","fixture-reply").put("seq",2);return result;
    }
    private static void checkRuntimeProjection()throws Exception {
        ObjectNode c=fixture();JsonNode result=WorkSummary.project(c,current(c));
        check(result.path("runtime_steps").size()==4,"four runtime stages share the existing status projection");
        for(JsonNode s:result.path("runtime_steps"))check(s.path("status").asText().equals("not_recorded")&&s.path("at").isNull(),"empty journal never invents progress");
        List<ObjectNode> logs=new ArrayList<>();
        for(String field:List.of("request_id","conversation_id","customer_id")) {
            ObjectNode polluted=event(c,"REQUEST_ACCEPTED",logs.size()+1);polluted.put(field,"other");logs.add(polluted);
        }
        ObjectNode polluted=event(c,"REQUEST_ACCEPTED",4);polluted.put("source","harness");logs.add(polluted);
        polluted=event(c,"REQUEST_ACCEPTED",5);((ObjectNode)polluted.path("payload")).put("through_seq",99);logs.add(polluted);
        polluted=event(c,"REQUEST_ACCEPTED",6);polluted.put("created_at","invalid");logs.add(polluted);
        result=WorkSummary.project(c,current(c),logs);
        check(step(result,"received").path("status").asText().equals("not_recorded"),"foreign request, owner, conversation, sequence and invalid events ignored");
        logs.clear();logs.add(event(c,"REQUEST_ACCEPTED",1));logs.add(event(c,"RUN_STARTED",2));
        for(String analyst:List.of("BASIC_INFO","EMOTION","PURCHASE_INTENT","CONCERN","ROUND_SCORE"))logs.add(event(c,analyst+"_COMPLETED",logs.size()+1));
        logs.add(event(c,"PYTHON_INTAKE_STARTED",8));
        result=WorkSummary.project(c,current(c),logs);
        check(step(result,"received").path("status").asText().equals("completed")&&step(result,"received").path("at").asText().endsWith("01Z"),"received timestamp comes from actual event");
        check(step(result,"analysis").path("status").asText().equals("running"),"sales analysis completion cannot finish parallel reception");
        logs.add(event(c,"PYTHON_INTAKE_COMPLETED",9));
        check(!step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("completed"),"preparation completion is not reply completion");
        logs.add(event(c,"PYTHON_RECEPTION_COMPLETED",10));
        result=WorkSummary.project(c,current(c),logs);
        check(step(result,"analysis").path("status").asText().equals("completed")&&step(result,"summary").path("status").asText().equals("pending"),"parallel completion does not claim full analysis saved");
        ObjectNode save=savedEvent(c,11);task(c).remove("analysis_writeback_receipt");logs.add(save);
        check(!step(WorkSummary.project(c,current(c),logs),"summary").path("status").asText().equals("completed"),"save event requires original verified receipt");
        savedReceipt(c);logs.remove(save);
        check(!step(WorkSummary.project(c,current(c),logs),"summary").path("status").asText().equals("completed"),"saved task without corresponding journal event does not fill history");
        logs.add(save);result=WorkSummary.project(c,current(c),logs);
        check(step(result,"summary").path("status").asText().equals("completed")&&step(result,"delivery").path("status").asText().equals("pending"),"save and reply synchronization remain separate");
        check(step(result,"analysis").path("at").asText().endsWith("10Z")&&step(result,"summary").path("at").asText().endsWith("11Z"),"known branch completion time is not replaced by later save time");
        ObjectNode send=event(c,"BUSINESS_REPLY_SYNCED",12);((ObjectNode)send.path("payload")).put("message_id","fixture-reply").put("seq",2);logs.add(send);
        task(c).put("phase","visible");
        check(!step(WorkSummary.project(c,current(c),logs),"delivery").path("status").asText().equals("completed"),"visible phase and sync event without receipt never mean sent");
        logs.remove(send);logs.add(deliveredEvent(c,12));ObjectNode before=c.deepCopy();
        result=WorkSummary.project(c,current(c),logs);
        check(step(result,"delivery").path("status").asText().equals("completed")&&result.path("reply_text").asText().equals("这是原轮次生成的回复。"),"actual reply remains separate from action suggestion");
        check(c.equals(before),"runtime and native projections are read only");
        ((ObjectNode)logs.get(logs.size()-1).path("payload")).put("message_id","other-reply");
        check(!step(WorkSummary.project(c,current(c),logs),"delivery").path("status").asText().equals("completed"),"foreign sync event cannot confirm another reply");
        for(JsonNode s:WorkSummary.project(c,current(c)).path("runtime_steps"))check(s.path("status").asText().equals("not_recorded"),"receipts alone do not reconstruct absent event history");

        c=fixture();logs=new ArrayList<>();logs.add(event(c,"RUN_STARTED",1));
        logs.add(event(c,"PURCHASE_INTENT_FAILED",2));
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("failed"),"analysis failure displayed");
        ObjectNode retry=event(c,"RUN_AUTO_RETRY_SCHEDULED",3);((ObjectNode)retry.path("payload")).put("stage","purchase_intent_error");logs.add(retry);
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("pending"),"scheduled retry supersedes failed attempt");
        logs.add(event(c,"PURCHASE_INTENT_STARTED",4));
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("running"),"actual retry start supersedes retry wait");
        for(String analyst:List.of("BASIC_INFO","EMOTION","PURCHASE_INTENT","CONCERN","ROUND_SCORE"))logs.add(event(c,analyst+"_COMPLETED",logs.size()+1));
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("completed"),"successful retry does not remain failed");
        ObjectNode failed=event(c,"RUN_FAILED",10);((ObjectNode)failed.path("payload")).put("error_code","analysis_sync_unconfirmed");logs.add(failed);
        check(step(WorkSummary.project(c,current(c),logs),"summary").path("status").asText().equals("failed"),"analysis save failure belongs to summary stage");
        logs.add(savedEvent(c,11));failed=event(c,"RUN_FAILED",12);((ObjectNode)failed.path("payload")).put("error_code","reply_sync_unconfirmed");logs.add(failed);
        result=WorkSummary.project(c,current(c),logs);
        check(step(result,"summary").path("status").asText().equals("completed")&&step(result,"delivery").path("status").asText().equals("failed"),"send failure cannot erase confirmed save");
        logs.add(deliveredEvent(c,13));
        check(step(WorkSummary.project(c,current(c),logs),"delivery").path("status").asText().equals("completed"),"successful synchronization clears earlier failure");
        c=fixture();logs=List.of(event(c,"REQUEST_ACCEPTED",1),savedEvent(c,2),event(c,"BUSINESS_REPLY_SYNCED",3));
        task(c).put("phase","suggested");c.put("reception_mode","HUMAN");
        check(step(WorkSummary.project(c,current(c),logs),"delivery").path("status").asText().equals("not_sent"),"human suggestions are never marked auto-sent");
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("completed"),"verified complete save can prove joined parallel branches with incomplete older journal");
        c=fixture();logs=List.of(event(c,"REQUEST_ACCEPTED",1),event(c,"RUN_CANCELLED",2));
        check(step(WorkSummary.project(c,current(c),logs),"analysis").path("status").asText().equals("stopped"),"observed cancellation stops remaining work");
        c=fixture();c.put("scope","business-fixture-scope");
        check(WorkSummary.project(c,current(c),List.of(event(c,"REQUEST_ACCEPTED",1))).isObject(),"already-prefixed scope is not prefixed twice");
    }

    private static ObjectNode nativePreparation(ObjectNode c) {
        ObjectNode source=task(c).putObject("reception_prepare_result");
        source.set("binding",task(c).path("analysis_binding").deepCopy());source.putObject("analysis").putArray("updates");
        source.putObject("projection").putObject("sales_facts");task(c).put("reception_prepare_status","completed");return source;
    }
    private static void nativeUpdate(ObjectNode source,String field,String evidence,String status) {
        ((com.fasterxml.jackson.databind.node.ArrayNode)source.path("analysis").path("updates")).addObject()
                .put("field",field).put("status",status).put("value",evidence).put("evidence",evidence).put("source","current");
    }
    private static void checkReceptionProjection()throws Exception {
        ObjectNode c=fixture();task(c).put("text","三个疗程多少钱，可以吃多久？");ObjectNode source=nativePreparation(c);
        nativeUpdate(source,"price_inquiry","三个疗程多少钱，可以吃多久？","answered");
        nativeUpdate(source,"package_duration_inquiry","三个疗程多少钱，可以吃多久？","answered");
        ObjectNode projection=(ObjectNode)source.path("projection");projection.putObject("answer_package").put("courses",3).put("bottles",12);
        projection.putObject("package").put("courses",3);
        JsonNode result=WorkSummary.project(c,current(c)),reception=result.path("reception");
        check(reception.path("conclusion").asText().contains("价格、使用周期"),"native joint price and duration question expressed in Chinese");
        check(reception.path("evidence").size()==1&&reception.toString().contains("3个疗程套餐"),"native customer quote deduplicated and inquiry subject retained");
        check(reception.toString().contains("未确认本次选购套餐")&&!reception.toString().contains("本次已记录的套餐选择"),"inquiry package is never rewritten as selected package");
        projection.putObject("purchase_package").put("id","one-course").put("courses",1);
        check(!WorkSummary.project(c,current(c)).path("reception").toString().contains("本次已记录的套餐选择"),"purchase package still requires customer selection evidence");
        task(c).put("text","三个疗程多少钱，可以吃多久？我先买一个疗程。");
        nativeUpdate(source,"package_choice","我先买一个疗程。","answered");
        reception=WorkSummary.project(c,current(c)).path("reception");
        check(reception.toString().contains("本轮答疑对象：3个疗程套餐")&&reception.toString().contains("本次已记录的套餐选择：1个疗程套餐"),"inquiry quantity and actual selected quantity remain separate");
        ((ObjectNode)source.path("binding")).put("request_id","foreign");
        check(WorkSummary.project(c,current(c)).path("reception").isNull(),"foreign native result excluded");
        source.set("binding",task(c).path("analysis_binding").deepCopy());((ObjectNode)source.path("binding")).remove("scope_key");
        check(WorkSummary.project(c,current(c)).path("reception").isNull(),"native result without original owner is not attributed to current request");
        source.set("binding",task(c).path("analysis_binding").deepCopy());task(c).put("reception_prepare_status","failed");
        check(WorkSummary.project(c,current(c)).path("reception").isNull(),"failed native preparation is not presented as a conclusion");
        task(c).put("reception_prepare_status","completed");((ObjectNode)source.path("analysis")).putArray("updates");
        nativeUpdate(source,"price_inquiry","客户已确认购买三疗程","answered");
        check(WorkSummary.project(c,current(c)).path("reception").isNull(),"unsupported native quote cannot fabricate topic or selection");
        c=fixture();source=nativePreparation(c);task(c).put("text","膝盖酸痛半年，目前没有用药。");
        nativeUpdate(source,"duration","半年","answered");nativeUpdate(source,"medication","目前没有用药","answered");
        reception=WorkSummary.project(c,current(c)).path("reception");
        check(reception.toString().contains("持续时间：半年")&&reception.toString().contains("当前用药：目前没有用药"),"native intake keeps answered negative medication fact and duration");
        task(c).put("reply_text","本轮实际生成的接待回复。");
        check(WorkSummary.project(c,current(c)).path("reply_text").asText().equals("本轮实际生成的接待回复。"),"reply text comes from original task reply, not suggestion");
        c=fixture();source=nativePreparation(c);task(c).put("text","好。");
        nativeUpdate(source,"quote_confirmation","好。","answered");projection=(ObjectNode)source.path("projection");
        projection.putObject("purchase_package").put("id","one-course").put("courses",1);projection.put("accepted_package","one-course");
        check(WorkSummary.project(c,current(c)).path("reception").toString().contains("本次已记录的套餐选择：1个疗程套餐"),"validated full quote confirmation can retain an actual selected package");
        c=fixture();source=nativePreparation(c);task(c).put("text","谢谢。");
        task(c).putObject("analysis_source").putArray("prior_messages").addObject().put("role","user").put("content","三个疗程可以吃多久？");
        ObjectNode oldFact=((ObjectNode)source.path("projection").path("sales_facts")).putObject("package_duration_inquiry")
                .put("status","answered").put("value","三个疗程可以吃多久？").put("evidence","三个疗程可以吃多久？").put("through_seq",0);
        check(WorkSummary.project(c,current(c)).path("reception").isNull(),"historical catalog question is not rewritten as a new question on thanks");
    }
    private static ObjectNode narrativeCase(String message,String intent,String category,int score,String quote,String guidance)throws Exception {
        ObjectNode c=fixture(),t=task(c);
        t.put("text",message);
        ObjectNode purchase=(ObjectNode)t.path("purchase_intent_analysis");
        purchase.put("category",category).put("purchase_intent_score",score).put("evidence",quote).put("response_guidance",guidance);
        ((ObjectNode)t.path("concern_analysis")).putObject("intent").put("text",intent).put("evidence",message);
        return c;
    }
    private static void checkNaturalNarratives()throws Exception {
        ObjectNode c=fixture();JsonNode result=WorkSummary.project(c,current(c));String summary=result.path("summary").asText();
        check(summary.contains("这个药多少钱？")&&summary.contains("了解价格")&&summary.contains("还没有明确表示要买"),"price question explains bounded intent using exact customer words");
        check(summary.contains("接下来建议根据真实商品资料回答价格"),"existing validated sales suggestion appears in narrative");
        check(!summary.contains("积分")&&!summary.contains("意向指数")&&!summary.contains("LV4")&&!summary.contains("客户意图："),"narrative does not concatenate technical fields or scores");
        check(decision(result,"round_score").path("change").asText().contains("0 → 61"),"detailed scoring explanation remains available");

        c=narrativeCase("有下单链接吗","询问是否有下单链接","consultation",20,"有下单链接吗","提供真实购买链接，不推定购买决定。");
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(summary.contains("有下单链接吗")&&summary.contains("了解购买方式")&&summary.contains("接下来建议提供真实购买链接"),"link request has readable reason, quote and next action");

        c=narrativeCase("谢谢","表达感谢","purchase_details",80,"我决定买两盒","按已确认数量继续说明购买方式。");
        ObjectNode t=task(c);
        t.putObject("purchase_intent_input").putArray("prior_messages").addObject().put("role","user").put("content","我决定买两盒");
        ((ObjectNode)t.path("purchase_intent_analysis")).putArray("evidence_source").addObject().put("role","user").put("current",false);
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(summary.contains("这轮说“谢谢”")&&summary.contains("此前“我决定买两盒”")&&summary.contains("已经明确要买"),"historical purchase evidence is attributed to its original turn");
        check(!summary.contains("还没有明确表示要买"),"thanks does not reset an existing purchase decision");

        c=narrativeCase("现在有时间了，继续刚才没回答的问题。","要求继续此前未回答的问题","consultation",20,"这个药多少钱？","依据真实价格回答。");
        t=task(c);
        t.putObject("purchase_intent_input").putArray("prior_messages").addObject().put("role","user").put("content","这个药多少钱？");
        ((ObjectNode)t.path("purchase_intent_analysis")).putArray("evidence_source").addObject().put("role","user").put("current",false);
        ((ObjectNode)t.path("concern_analysis").path("ai_action_suggestion")).put("text","先确认客户指的是哪个尚未回答的问题。");
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(summary.contains("此前“这个药多少钱？”")&&summary.contains("了解价格")
                &&summary.contains("接下来建议先确认客户指的是哪个尚未回答的问题")&&!summary.contains("依据真实价格回答")
                &&!summary.contains("。”。"),"current suggestion and punctuation remain natural when intent evidence comes from history");

        String conditional="如果医生确认适合我，我就买；现在还没有完成评估，也还没有决定具体买几瓶。";
        c=narrativeCase(conditional,"有前提的购买表态","conditional",40,conditional,"保留适用性前提，回答已有商品信息。");
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(summary.contains("“"+conditional+"”")&&summary.contains("还不能确认这个前提已满足"),"long source quote preserves condition and negation without a 32-character cutoff");

        c=narrativeCase("先不买了，等下个月再考虑。","暂缓购买","postponed",0,"先不买了，等下个月再考虑。","尊重暂缓购买的决定。");
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(summary.contains("明确暂缓")&&summary.contains("接下来建议尊重暂缓购买"),"postponement stays effective in explanation and next action");

        String[] states={"reported","resolved","negated"};
        String[] messages={"我爸担心买了没效果，我自己还想了解。","我之前担心效果，现在不担心了。","我不是嫌贵，就是问问价格。"};
        String[] explanations={"转述他人的顾虑","先前的顾虑已经解决","否认这项顾虑"};
        for(int i=0;i<states.length;i++) {
            c=narrativeCase(messages[i],"说明顾虑情况","consultation",20,messages[i],"回应客户本轮表达。");
            t=task(c);
            ObjectNode concern=((ObjectNode)t.path("concern_analysis")).putArray("concerns").addObject()
                    .put("type","效果或价格").put("description","原轮次已核验的顾虑状态").put("state",states[i]);
            concern.putArray("evidence").addObject().put("message_key","fixture-message-1").put("quote",messages[i]);
            summary=WorkSummary.project(c,current(c)).path("summary").asText();
            check(summary.contains(messages[i])&&summary.contains(explanations[i]),"concern state preserved: "+states[i]);
        }

        c=narrativeCase("这个药多少钱？","询价","consultation",20,"这个药多少钱？","已替客户下单并安排发货");
        t=task(c);t.put("purchase_intent_status","failed").put("concern_status","failed");
        ((ObjectNode)t.path("concern_analysis").path("ai_action_suggestion")).put("text","已经安排发货");
        result=WorkSummary.project(c,current(c));summary=result.path("summary").asText();
        check(result.path("action_suggestion").isNull()&&!summary.contains("安排发货")&&!summary.contains("已替客户下单"),"failed stages cannot supply a fabricated next action");

        c=narrativeCase("先了解一下","一般咨询","consultation",20,"销售说我决定买两盒","按原话回应。");
        t=task(c);t.putObject("purchase_intent_input").putArray("prior_messages").addObject().put("role","assistant").put("content","销售说我决定买两盒");
        summary=WorkSummary.project(c,current(c)).path("summary").asText();
        check(!summary.contains("销售说我决定买两盒")&&!summary.contains("已经明确要买"),"assistant text cannot become customer purchase evidence in narrative");
    }
    private static void checkSavedSamples(String path,String output)throws Exception {
        JsonNode samples=JSON.readTree(java.nio.file.Files.readString(java.nio.file.Path.of(path)));
        var proof=JSON.createArrayNode();
        for(JsonNode sample:samples) {
            ObjectNode customer=(ObjectNode)sample.path("customer");
            ObjectNode current=(ObjectNode)sample.path("current");
            if(current.path("target_hash_source").isObject())current.put("target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(current.path("target_hash_source"))));
            JsonNode result=WorkSummary.project(customer,current);
            check(result.isObject(),"saved sample "+customer.path("customer_id").asText()+" has verified summary");
            ObjectNode row=proof.addObject();row.set("customer_id",customer.path("customer_id"));
            row.set("working_summary",result);row.set("current_analysis_revision",current.path("analysis_revision"));
            if(current.hasNonNull("analysis_revision")&&result.path("binding").hasNonNull("analysis_revision"))
                check(result.path("binding").path("analysis_revision").asLong()==current.path("analysis_revision").asLong(),"saved sample revision current");
        }
        if(output==null)System.out.println(proof.toPrettyString());
        else {
            var destination=java.nio.file.Path.of(output);java.nio.file.Files.createDirectories(destination.getParent());
            java.nio.file.Files.writeString(destination,proof.toPrettyString());System.out.println(destination.toAbsolutePath());
        }
        System.out.println("WorkSummaryContractCheck: "+checks+" saved-sample checks passed (read-only projection)");
    }
}
