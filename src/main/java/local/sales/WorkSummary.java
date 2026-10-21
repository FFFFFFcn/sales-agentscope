package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;

/** Read-only, evidence-backed sales projection. Never calls a model or changes a task. */
final class WorkSummary {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final Map<String,String> INTENTS = Map.ofEntries(
            Map.entry("consultation", "一般咨询"), Map.entry("concern", "购买顾虑"),
            Map.entry("conditional", "条件性购买"), Map.entry("purchase_exploration", "探索购买方式"),
            Map.entry("explicit_purchase", "明确购买"), Map.entry("purchase_details", "确认购买细节"),
            Map.entry("declined", "明确不买"), Map.entry("postponed", "暂缓购买"),
            Map.entry("order_report", "自述已下单"), Map.entry("payment_report", "自述已付款"),
            Map.entry("unknown", "购买意向未明确"));
    private static final Map<String,Integer> INTENT_SCORES = Map.of(
            "consultation",20,"concern",20,"conditional",40,"purchase_exploration",50,
            "explicit_purchase",60,"purchase_details",80,"declined",0,"postponed",0);
    private static final Map<String,String> INTENT_RULES = Map.ofEntries(
            Map.entry("consultation","一般问价、规格、渠道或付款方式咨询，尚无具体本人购买推进，意向指数为 20。"),
            Map.entry("concern","存在购买顾虑，尚无更高的有效购买承诺，意向指数为 20。"),
            Map.entry("conditional","有条件性购买承诺，条件尚未确认满足，意向指数为 40。"),
            Map.entry("purchase_exploration","主动探索本人购买方式，尚未明确决定购买，意向指数为 50。"),
            Map.entry("explicit_purchase","已有有效明确购买决定，尚未确认具体交易安排，意向指数为 60。"),
            Map.entry("purchase_details","已有有效购买决定，并确认实际数量、规格或交易安排，意向指数为 80。"),
            Map.entry("declined","明确拒绝本次购买，意向指数为 0。"),
            Map.entry("postponed","明确暂缓本次购买，意向指数为 0。"),
            Map.entry("unknown","购买阶段缺少有效依据，不输出意向指数。"),
            Map.entry("order_report","客户自述已下单，需与真实订单回执分别核对，不输出意向指数。"),
            Map.entry("payment_report","客户自述已付款，需与真实支付回执分别核对，不输出意向指数。"));
    private static final Map<String,String> BASIC_LABELS = Map.of(
            "address","称呼","gender","性别","phone","电话","diseases","疾病或症状");
    private WorkSummary() {}

    /** Supplies one event at a time; implementations need not retain event bodies. */
    @FunctionalInterface
    interface EventSource {
        void forEach(Consumer<JsonNode> consumer);
    }

    static EventSource eventSource(List<? extends JsonNode> events) {
        return consumer -> { if(events!=null)events.forEach(consumer); };
    }

    /** Current comes from the same upstream status read; profile write versions intentionally do not gate display. */
    static JsonNode project(ObjectNode customer, JsonNode current) {
        return project(customer,current,List.of());
    }

    static JsonNode project(ObjectNode customer, JsonNode current, List<? extends JsonNode> events) {
        return project(customer,current,eventSource(events));
    }

    static JsonNode project(ObjectNode customer, JsonNode current, EventSource events) {
        String request = text(customer,"last_job");
        JsonNode task = customer.path("jobs").path(request), binding = effectiveBinding(task);
        if (request.isEmpty() || !task.isObject() || !request.equals(text(task,"request_id"))
                || Set.of("cancelled","superseded").contains(text(task,"phase")) || !binding.isObject()
                || !current.isObject() || !currentBinding(customer,task,binding,current)) return JSON.nullNode();
        for (String field : List.of("basic_info_binding","purchase_intent_binding","round_score_binding"))
            if (task.hasNonNull(field) && !compatible(task.path(field),binding,customer,current)) return JSON.nullNode();
        for (JsonNode other : List.of(task.path("concern_input").path("binding"),
                task.path("concern_analysis").path("binding"), task.path("concern_record").path("execution_binding"),
                task.path("concern_analysis").path("execution_binding"),task.path("round_score_result").path("binding"),
                task.path("reception_prepare_input").path("binding"),task.path("reception_input").path("binding")))
            if (other.isObject() && !compatible(other,binding,customer,current)) return JSON.nullNode();
        for (String field : List.of("basic_info_analysis","emotion_analysis","purchase_intent_analysis")) {
            JsonNode result = task.path(field);
            if (result.isObject() && !request.equals(text(result,"request_id"))) return JSON.nullNode();
        }
        JsonNode scoreResult=task.path("round_score_result");
        if (scoreResult.hasNonNull("original_request_id") && !request.equals(text(scoreResult,"original_request_id"))) return JSON.nullNode();

        ObjectNode result = JSON.createObjectNode(), visibleBinding=result.putObject("binding");
        for (String field : List.of("customer_id","conversation_id","profile_id","request_id","through_message_key",
                "through_message_seq","control_version","business_control_version","target_id","analysis_revision","input_revision","reply_workflow_version"))
            if (binding.hasNonNull(field)) visibleBinding.set(field,binding.path(field).deepCopy());
        for(String field:List.of("input_revision","reply_workflow_version"))
            if(task.has(field))visibleBinding.set(field,task.path(field).deepCopy());
        if(text(task,"analysis_workflow_version").equals("full-sales-analysis-v7-reply-context"))
            visibleBinding.put("reply_workflow_version","reply-execution-v1");
        JsonNode savedRevision=task.path("analysis_writeback_receipt").path("upstream_receipt").path("analysis_revision");
        if(savedReceipt(task) && savedRevision.isNumber())visibleBinding.set("analysis_revision",savedRevision.deepCopy());
        result.put("phase",text(task,"phase")).put("customer_message",text(task,"text"));
        for(String field:List.of("reply_workflow_version","input_revision","covered_customer_message_ids"))
            if(task.has(field))result.set(field,task.path(field).deepCopy());
        if(text(task,"analysis_workflow_version").equals("full-sales-analysis-v7-reply-context"))
            result.put("reply_workflow_version","reply-execution-v1");
        ArrayNode decisions=result.putArray("decisions");
        ObjectNode purchase=purchase(task,binding), concern=concern(task,binding), score=score(task,binding);
        decisions.add(purchase).add(concern).add(score).add(emotion(task,binding)).add(basic(task,binding));
        String intent = text(task.path("concern_analysis").path("intent"),"text");
        if (intent.isEmpty() || !grounded(task,text(task.path("concern_analysis").path("intent"),"evidence"),""))
            intent=purchase.path("conclusion").isNull()?"":INTENTS.getOrDefault(text(task.path("purchase_intent_analysis"),"category"),"");
        nullable(result,"intent",intent);
        JsonNode suggestion=task.path("concern_analysis").path("ai_action_suggestion").path("text");
        nullable(result,"action_suggestion",concern.path("status").asText().equals("completed") && suggestion.isTextual()?suggestion.asText():"");
        result.put("persistence_status",persistence(task));
        result.put("delivery_status",delivered(task)?"confirmed":text(task,"phase").equals("suggested")?"not_sent":
                Set.of("review","failed").contains(text(task,"phase"))&&text(task,"reason_code").startsWith("reply_sync")?"failed":"pending");
        result.put("summary",summary(task,intent,purchase,concern,text(result,"action_suggestion")));
        result.set("runtime_steps",runtimeSteps(customer,task,binding,current,events));
        result.set("reception",reception(customer,task,binding,current));
        nullable(result,"reply_text",text(task,"reply_text"));
        return result;
    }

    private static boolean currentBinding(JsonNode c,JsonNode task,JsonNode b,JsonNode current) {
        for (String field : List.of("customer_id","conversation_id","enterprise_id","account_id","control_version","business_control_version"))
            if (!b.hasNonNull(field) || !same(b.path(field),c.path(field))) return false;
        if (!b.hasNonNull("profile_id") || !same(b.path("profile_id"),c.path("customer_profile_id"))
                || !b.path("request_id").equals(task.path("request_id")) || text(b,"through_message_key").isEmpty()
                || text(task,"text").isEmpty() || !b.path("through_message_seq").isIntegralNumber()
                || b.path("through_message_seq").asLong()<1 || !same(b.path("through_message_seq"),task.path("through_seq"))
                || !same(task.path("control_version"),c.path("control_version"))
                || !same(task.path("business_control_version"),c.path("business_control_version"))) return false;
        for (String field : List.of("customer_id","conversation_id","profile_id","control_version"))
            if (!current.hasNonNull(field) || !same(current.path(field),b.path(field))) return false;
        String target=text(b,"target_id");
        if (target.isEmpty() || !target.equals(text(current,"target_id"))) return false;
        JsonNode frozenTarget=task.path("analysis_score_snapshot").path("target");
        if (!frozenTarget.isObject()) frozenTarget=b.path("target");
        if (!frozenTarget.isObject() || text(current,"target_hash").isEmpty()
                || !RoundScoreAgent.hash(RoundScoreAgent.canonical(frozenTarget)).equals(text(current,"target_hash"))) return false;
        JsonNode revision=savedReceipt(task)?task.path("analysis_writeback_receipt").path("upstream_receipt").path("analysis_revision"):b.path("analysis_revision");
        if(current.hasNonNull("analysis_revision") && revision.isNumber() && !same(current.path("analysis_revision"),revision))return false;
        long through=b.path("through_message_seq").asLong(),last=current.path("last_message_seq").asLong(-1);
        return compatible(b,b,c,current) && latestMatches(task,through,c.path("last_message_seq").asLong(-1)) && latestMatches(task,through,last);
    }

    private static boolean latestMatches(JsonNode task,long through,long last) {
        return last==through || delivered(task) && task.path("sync_receipt").path("seq").asLong(-1)==last;
    }
    private static boolean delivered(JsonNode task) {
        JsonNode receipt=task.path("sync_receipt");
        return text(task,"phase").equals("visible") && receipt.isObject() && text(receipt,"status").equals("visible")
                && !text(receipt,"message_id").isEmpty() && receipt.path("seq").isIntegralNumber()
                && receipt.path("seq").asLong()>task.path("through_seq").asLong()
                && text(receipt,"conversation_id").equals(text(task.path("analysis_binding"),"conversation_id"));
    }
    private static boolean compatible(JsonNode other,JsonNode b,JsonNode c,JsonNode current) {
        if (!other.isObject() || !other.hasNonNull("request_id") || !other.hasNonNull("conversation_id")) return false;
        for (String field : List.of("customer_id","conversation_id","profile_id","enterprise_id","account_id","request_id",
                "control_version","business_control_version","target_id","through_message_seq","through_message_key","analysis_revision"))
            if (other.hasNonNull(field) && !same(other.path(field),b.path(field))) return false;
        for (String field : List.of("original_request_id"))
            if (other.hasNonNull(field) && !same(other.path(field),b.path("request_id"))) return false;
        for (String field : List.of("seq","through_seq"))
            if (other.hasNonNull(field) && !same(other.path(field),b.path("through_message_seq"))) return false;
        if (other.hasNonNull("message_key") && !other.path("message_key").equals(b.path("through_message_key"))) return false;
        String scope=scopeKey(c);
        for (String field : List.of("scope","scope_key"))
            if (other.hasNonNull(field) && !text(other,field).equals(scope)) return false;
        if (other.hasNonNull("target_hash") && !same(other.path("target_hash"),current.path("target_hash"))) return false;
        return true;
    }

    static String scopeKey(JsonNode customer) {
        String scope=text(customer,"scope");
        return scope.startsWith("business-")?scope:"business-"+scope;
    }

    private record RuntimeSignal(String status,String at,long order) {}
    private static final List<String> ANALYSTS=List.of("BASIC_INFO","EMOTION","PURCHASE_INTENT","CONCERN","ROUND_SCORE");

    /** Observed parallel branches and verified receipts, never inferred completion from the task phase. */
    static ArrayNode runtimeSteps(JsonNode customer,JsonNode task,JsonNode binding,JsonNode current,
            List<? extends JsonNode> supplied) {
        return runtimeSteps(customer,task,binding,current,eventSource(supplied));
    }

    static ArrayNode runtimeSteps(JsonNode customer,JsonNode task,JsonNode binding,JsonNode current,
            EventSource events) {
        Map<String,RuntimeSignal> branches=new HashMap<>();
        Map<String,RuntimeSignal> stages=new HashMap<>();
        boolean[] nativeReception={task.has("reception_prepare_input")||task.has("reception_input")
                ||task.has("reception_prepare_result")||task.has("reception_result")};
        events.forEach(event -> {
            if(!runtimeEvent(event,customer,task,binding,current))return;
            String type=text(event,"type");
            JsonNode payload=event.path("payload");
            if(type.equals("REQUEST_ACCEPTED"))putRuntime(stages,"received","completed",event);
            else if(type.equals("RUN_STARTED")||type.equals("ANALYSIS_FROZEN"))putRuntime(stages,"started","running",event);
            else if(type.equals("RUN_CANCELLED")||type.equals("RUN_SUPERSEDED"))putRuntime(stages,"stopped","stopped",event);
            else if(type.equals("REPLY_GENERATED"))putRuntime(branches,"reception","completed",event);
            else if(type.equals("REPLY_SUGGESTED"))putRuntime(stages,"suggested","not_sent",event);
            else if(type.equals("REPLY_FAILED")) {
                String stage=text(payload,"error_code");
                if(stage.isBlank())stage=text(task,"reason_code");
                if(stage.startsWith("reply_sync"))putRuntime(stages,"delivery","failed",event);
                else putRuntime(branches,"reception","failed",event);
            }
            else if(type.equals("FULL_ANALYSIS_SAVE_STARTED"))putRuntime(stages,"summary","running",event);
            else if(type.equals("BUSINESS_REPLY_SYNC_STARTED"))putRuntime(stages,"delivery","running",event);
            else if(type.equals("FULL_ANALYSIS_BUSINESS_SAVED")&&savedReceipt(task)
                    &&receiptMatches(payload.path("receipt"),binding))putRuntime(stages,"saved","completed",event);
            else if(type.equals("BUSINESS_REPLY_SYNCED")&&delivered(task)
                    &&payload.path("message_id").equals(task.path("sync_receipt").path("message_id"))
                    &&same(payload.path("seq"),task.path("sync_receipt").path("seq")))putRuntime(stages,"sent","completed",event);
            else if(type.equals("RUN_FAILED")||type.equals("RUN_AUTO_RETRY_SCHEDULED")) {
                String stage=text(payload,type.equals("RUN_FAILED")?"error_code":"stage");
                String status=type.equals("RUN_FAILED")?"failed":"pending",branch=runtimeBranch(stage);
                if(stage.startsWith("reply_sync"))putRuntime(stages,"delivery",status,event);
                else if(stage.startsWith("analysis_sync"))putRuntime(stages,"summary",status,event);
                else if(!branch.isEmpty())putRuntime(branches,branch,status,event);
                else if(type.equals("RUN_FAILED"))putRuntime(branches,"workflow",status,event);
            } else {
                for(String analyst:ANALYSTS) {
                    if(type.equals(analyst+"_STARTED"))putRuntime(branches,analyst,"running",event);
                    else if(type.equals(analyst+"_COMPLETED"))putRuntime(branches,analyst,"completed",event);
                    else if(type.equals(analyst+"_FAILED"))putRuntime(branches,analyst,"failed",event);
                }
                if(type.startsWith("PYTHON_INTAKE_")||type.startsWith("PYTHON_RECEPTION_")) {
                    nativeReception[0]=true;
                    if(type.endsWith("_FAILED"))putRuntime(branches,"reception","failed",event);
                    else if(type.equals("PYTHON_RECEPTION_COMPLETED"))putRuntime(branches,"reception","completed",event);
                    else if(type.endsWith("_STARTED"))putRuntime(branches,"reception","running",event);
                    else if(type.equals("PYTHON_INTAKE_COMPLETED"))putRuntime(branches,"reception","pending",event);
                }
            }
        });
        RuntimeSignal received=stages.get("received"),started=stages.get("started"),saved=stages.get("saved"),sent=stages.get("sent"),
                summary=stages.get("summary"),delivery=stages.get("delivery"),stopped=stages.get("stopped");
        RuntimeSignal analysis=null;
        boolean complete=!branches.containsKey("workflow")&&ANALYSTS.stream().allMatch(id->branches.containsKey(id)&&branches.get(id).status().equals("completed"))
                &&(!nativeReception[0]||branches.containsKey("reception")&&branches.get("reception").status().equals("completed"));
        if(complete)analysis=latestRuntime(branches.values().stream().filter(value->value.status().equals("completed")).toList(),"completed");
        else if(saved!=null)analysis=saved;
        else {
            for(String status:List.of("failed","running","pending")) {
                analysis=latestRuntime(branches.values().stream().filter(value->value.status().equals(status)).toList(),status);
                if(analysis!=null)break;
            }
            if(analysis==null)analysis=started!=null?started:received==null?null:new RuntimeSignal("pending",null,received.order());
            if(stopped!=null)analysis=stopped;
        }
        boolean observed=received!=null||started!=null||!branches.isEmpty()||saved!=null||sent!=null;
        if(saved!=null)summary=saved;
        else if(stopped!=null)summary=stopped;
        else if(summary==null&&observed)summary=new RuntimeSignal("pending",null,0);
        if(sent!=null)delivery=sent;
        else if(stages.containsKey("suggested"))delivery=stages.get("suggested");
        else if(text(task,"phase").equals("suggested")||text(customer,"reception_mode").equalsIgnoreCase("human")
                ||text(customer,"business_reception_mode").equalsIgnoreCase("human")
                ||!text(task,"reply_workflow_version").equals("reply-execution-v1")
                    &&!text(task,"analysis_workflow_version").equals("full-sales-analysis-v7-reply-context")
                    &&task.has("auto_delivery_allowed")&&!task.path("auto_delivery_allowed").asBoolean())
            delivery=new RuntimeSignal("not_sent",null,0);
        else if(stopped!=null)delivery=stopped;
        else if(delivery==null&&observed)delivery=new RuntimeSignal("pending",null,0);
        ArrayNode result=JSON.createArrayNode();
        runtimeStep(result,"received","接收消息",received);runtimeStep(result,"analysis","分析与接待",analysis);
        runtimeStep(result,"summary","汇总结果",summary);runtimeStep(result,"delivery","回复同步",delivery);
        return result;
    }

    private static RuntimeSignal runtimeSignal(String status,JsonNode event) {
        return new RuntimeSignal(status,text(event,"created_at"),event.path("seq").asLong());
    }
    private static void putRuntime(Map<String,RuntimeSignal> signals,String key,String status,JsonNode event) {
        RuntimeSignal next=runtimeSignal(status,event),previous=signals.get(key);
        // Retain stable-sort semantics for arbitrary List order without retaining event bodies.
        if(previous==null||next.order()>=previous.order())signals.put(key,next);
    }
    private static RuntimeSignal latestRuntime(java.util.Collection<RuntimeSignal> signals,String status) {
        RuntimeSignal latest=signals.stream().max(Comparator.comparingLong(RuntimeSignal::order)).orElse(null);
        return latest==null?null:new RuntimeSignal(status,latest.at(),latest.order());
    }
    private static void runtimeStep(ArrayNode result,String id,String label,RuntimeSignal signal) {
        ObjectNode step=result.addObject().put("id",id).put("label",label).put("status",signal==null?"not_recorded":signal.status());
        nullable(step,"at",signal==null?"":signal.at());
    }
    private static String runtimeBranch(String stage) {
        if(stage.startsWith("basic_info"))return "BASIC_INFO";
        if(stage.startsWith("emotion"))return "EMOTION";
        if(stage.startsWith("purchase_intent"))return "PURCHASE_INTENT";
        if(stage.startsWith("concern"))return "CONCERN";
        if(stage.startsWith("round_score"))return "ROUND_SCORE";
        if(stage.startsWith("python_")||stage.equals("model_error"))return "reception";
        return "";
    }
    private static boolean runtimeEvent(JsonNode event,JsonNode customer,JsonNode task,JsonNode binding,JsonNode current) {
        if(!event.isObject()||!text(event,"source").equals("host")||text(event,"id").isBlank()
                ||!text(event,"customer_id").equals(scopeKey(customer))
                ||!event.path("request_id").equals(task.path("request_id"))
                ||!event.path("conversation_id").equals(binding.path("conversation_id"))
                ||!event.path("seq").isIntegralNumber()||event.path("seq").asLong()<1)return false;
        try{Instant.parse(text(event,"created_at"));}catch(Exception invalid){return false;}
        JsonNode payload=event.path("payload");
        if(payload.hasNonNull("binding")&&!compatible(payload.path("binding"),binding,customer,current))return false;
        if(text(event,"type").equals("REQUEST_ACCEPTED")&&payload.hasNonNull("through_seq")
                &&!same(payload.path("through_seq"),binding.path("through_message_seq")))return false;
        for(String field:List.of("purchase_intent_analysis","concern_analysis","emotion_analysis","basic_info_analysis")) {
            JsonNode analysis=payload.path(field);
            if(analysis.hasNonNull("request_id")&&!analysis.path("request_id").equals(task.path("request_id")))return false;
            for(String key:List.of("binding","execution_binding"))
                if(analysis.hasNonNull(key)&&!compatible(analysis.path(key),binding,customer,current))return false;
        }
        return true;
    }
    private static boolean receiptMatches(JsonNode receipt,JsonNode binding) {
        if(!text(receipt,"persistence_status").equals("saved"))return false;
        for(String field:List.of("customer_id","conversation_id","profile_id","request_id","through_message_key","through_message_seq"))
            if(!receipt.hasNonNull(field)||!same(receipt.path(field),binding.path(field)))return false;
        return !receipt.hasNonNull("target_id")||same(receipt.path("target_id"),binding.path("target_id"));
    }

    private static final Map<String,String> RECEPTION_TOPICS=Map.ofEntries(
            Map.entry("dosage_form_inquiry","剂型与用法"),Map.entry("price_inquiry","价格"),Map.entry("package_duration_inquiry","使用周期"),
            Map.entry("product_intro_request","产品介绍"),Map.entry("efficacy_inquiry","效果"),
            Map.entry("efficacy_time_inquiry","见效时间"),Map.entry("small_course_efficacy_concern","小周期效果顾虑"),
            Map.entry("gift_inquiry","赠品"),Map.entry("suitability_inquiry","适用情况"),
            Map.entry("shipping_inquiry","发货与物流"),Map.entry("refund_request","退款"),
            Map.entry("request_link","购买入口"));
    private static final Map<String,String> RECEPTION_FIELDS=Map.of(
            "location","不适部位","duration","持续时间","symptoms","症状",
            "diagnosis","就诊情况","medication","当前用药","product_history","本品使用经历");

    /** Translate only recorded native facts; a package discussed in a question is never a purchase choice. */
    private static JsonNode reception(JsonNode customer,JsonNode task,JsonNode binding,JsonNode current) {
        JsonNode source=JSON.nullNode();
        for(String field:List.of("reception_result","reception_prepare_result")) {
            JsonNode candidate=task.path(field);
            String status=field.equals("reception_result")?"reception_status":"reception_prepare_status";
            if(candidate.isObject()&&text(task,status).equals("completed")
                    &&(text(candidate.path("binding"),"scope").equals(scopeKey(customer))
                        ||text(candidate.path("binding"),"scope_key").equals(scopeKey(customer)))
                    &&compatible(candidate.path("binding"),binding,customer,current)) {source=candidate;break;}
        }
        if(!source.isObject())return JSON.nullNode();
        JsonNode projection=source.path("projection"),analysis=source.path("analysis");
        ObjectNode result=JSON.createObjectNode();ArrayNode details=result.putArray("details");result.putArray("evidence");
        List<String> topics=new ArrayList<>();
        for(String field:List.of("price_inquiry","package_duration_inquiry","product_intro_request","efficacy_inquiry",
                "efficacy_time_inquiry","small_course_efficacy_concern",
                "gift_inquiry","suitability_inquiry","shipping_inquiry","refund_request","request_link")) {
            JsonNode fact=receptionFact(task,projection,analysis,field,true);
            if(fact.isObject()&&evidence(result,task,text(fact,"evidence"),""))topics.add(RECEPTION_TOPICS.get(field));
        }
        List<String> intake=new ArrayList<>();
        if(topics.isEmpty())for(String field:List.of("location","duration","symptoms","diagnosis","medication","product_history")) {
            JsonNode fact=receptionFact(task,projection,analysis,field,true);
            if(fact.isObject()&&evidence(result,task,text(fact,"evidence"),"")) {
                String value=text(fact,"value");
                if(!value.isBlank()&&text(fact,"evidence").contains(value))intake.add(RECEPTION_FIELDS.get(field)+"："+value+"。");
            }
        }
        JsonNode chosen=projection.path("purchase_package"),choice=receptionFact(task,projection,analysis,"package_choice",false);
        JsonNode acceptance=receptionFact(task,projection,analysis,"package_acceptance",false);
        JsonNode confirmation=receptionFact(task,projection,analysis,"quote_confirmation",false);
        boolean selected=chosen.isObject()&&!packageLabel(chosen).isEmpty()
                &&(choice.isObject()&&evidence(result,task,text(choice,"evidence"),"")
                    ||!text(chosen,"id").isEmpty()
                        &&text(chosen,"id").equals(text(projection,"accepted_package"))
                        &&(acceptance.isObject()&&evidence(result,task,text(acceptance,"evidence"),"")
                            ||confirmation.isObject()&&evidence(result,task,text(confirmation,"evidence"),"")));
        if(topics.isEmpty()&&intake.isEmpty()&&!selected)return JSON.nullNode();
        result.put("conclusion",!topics.isEmpty()?"本轮关注"+String.join("、",topics)+"。":selected?"客户已有明确的套餐选择。":"已整理本轮补充的情况。");
        if(!topics.isEmpty()) {
            String answer=packageLabel(projection.path("answer_package"));
            if(!answer.isEmpty())details.add("本轮答疑对象："+answer+"。");
            if(topics.contains("使用周期"))details.add("使用周期按本轮咨询的套餐资料回答，不据此推算客户已经服用了多久。");
            if(topics.contains("价格"))details.add("价格按本轮咨询对象核对，询价本身不表示购买决定。");
        } else for(String line:intake)details.add(line);
        if(selected)details.add("本次已记录的套餐选择："+packageLabel(chosen)+"。");
        else if(topics.contains("价格")||topics.contains("使用周期"))details.add("当前接待记录未确认本次选购套餐。");
        return result;
    }

    private static JsonNode receptionFact(JsonNode task,JsonNode projection,JsonNode analysis,String field,boolean currentOnly) {
        for(JsonNode update:analysis.path("updates"))if(text(update,"field").equals(field)
                &&text(update,"status").equals("answered")&&grounded(task,text(update,"evidence"),"")
                &&(!currentOnly||(text(update,"source").isEmpty()||text(update,"source").equals("current"))
                    &&text(task,"text").contains(text(update,"evidence"))))return update;
        JsonNode fact=projection.path("sales_facts").path(field);
        boolean currentFact=fact.hasNonNull("through_seq")?same(fact.path("through_seq"),task.path("through_seq")):
                !text(fact,"evidence").isBlank()&&text(task,"text").contains(text(fact,"evidence"));
        return text(fact,"status").equals("answered")&&grounded(task,text(fact,"evidence"),"")
                &&(!currentOnly||currentFact)?fact:JSON.nullNode();
    }
    private static String packageLabel(JsonNode value) {
        JsonNode courses=value.path("courses"),bottles=value.path("bottles");
        if(courses.isIntegralNumber()&&courses.asInt()>0)return courses.asInt()+"个疗程套餐";
        if(bottles.isIntegralNumber()&&bottles.asInt()>0)return bottles.asInt()+"瓶套餐";
        return "";
    }

    private static ObjectNode purchase(JsonNode task,JsonNode binding) {
        JsonNode analysis=task.path("purchase_intent_analysis");
        String category=text(analysis,"category"),quote=text(analysis,"evidence"),label=INTENTS.get(category);
        Integer expected=INTENT_SCORES.get(category);
        boolean valid=analysis.isObject() && label!=null && (expected==null?analysis.path("purchase_intent_score").isNull():
                analysis.path("purchase_intent_score").isIntegralNumber()&&analysis.path("purchase_intent_score").asInt()==expected)
                && (category.equals("unknown")?quote.isEmpty():grounded(task,quote,""));
        ObjectNode d=decision("purchase_intent","购买意向",state(task,"purchase_intent_status",valid));
        if (valid) {
            d.put("conclusion",label+(expected==null?"；意向指数未评分":"；意向指数 "+expected));
            d.put("rule",INTENT_RULES.get(category)+"意向指数与积分分别计算，不表示成交概率。");
            evidence(d,task,quote,"");
        }
        return d;
    }
    private static ObjectNode concern(JsonNode task,JsonNode binding) {
        JsonNode analysis=task.path("concern_analysis"),items=analysis.path("concerns");
        boolean valid=analysis.isObject() && items.isArray() && analysis.path("binding").isObject();
        ObjectNode d=decision("concern","意图与顾虑",state(task,"concern_status",valid));
        if (valid) {
            d.put("rule","依据客户原话识别顾虑；普通问价不自动记为价格顾虑。");
            List<String> conclusions=new ArrayList<>();
            for (JsonNode item:items) {
                String description=text(item,"description"),state=text(item,"state");
                boolean supported=false;
                for (JsonNode e:item.path("evidence")) if (evidence(d,task,text(e,"quote"),text(e,"message_key"))) supported=true;
                if (!supported || description.isEmpty()) continue;
                conclusions.add(description+switch(state){case "resolved"->"（已缓解）";case "negated"->"（客户已否认）";case "reported"->"（转述）";default->"";});
            }
            d.put("conclusion",items.isEmpty()?"本轮未识别到具体顾虑":conclusions.isEmpty()?"顾虑依据未记录完整":String.join("；",conclusions));
            JsonNode intent=analysis.path("intent");evidence(d,task,text(intent,"evidence"),text(binding,"through_message_key"));
        }
        return d;
    }
    private static ObjectNode score(JsonNode task,JsonNode binding) {
        JsonNode result=task.path("round_score_result");
        boolean valid=result.path("binding").isObject() && result.path("current_round_score").isNumber()
                && result.path("previous_score").isNumber();
        ObjectNode d=decision("round_score","积分与阶段",state(task,"round_score_status",valid));
        if (valid) {
            String before=number(result.path("previous_score")),after=number(result.path("current_round_score")),stage=text(result,"current_stage");
            d.put("conclusion","本轮积分 "+after+(stage.isEmpty()?"":"，阶段 "+stage));
            List<String> changes=new ArrayList<>();
            for (JsonNode change:result.path("score_changes")) if (change.path("points").isNumber()&&!text(change,"name").isEmpty()) {
                BigDecimal points=change.path("points").decimalValue();
                changes.add(text(change,"name")+" "+(points.signum()>0?"+":"")+number(change.path("points")));
            }
            JsonNode upgrade=result.path("upgrade_assessment");
            if (upgrade.path("floor").isNumber() && upgrade.path("floor").decimalValue().signum()>0)
                changes.add(text(upgrade,"matched_level")+" 下限 "+number(upgrade.path("floor")));
            d.put("change",before+" → "+after+(changes.isEmpty()?"":"（"+String.join("；",changes)+"）"));
            d.put("rule",changes.isEmpty()?"沿用原轮次已保存的计分结果；积分与意向指数分别计算。":String.join("；",changes)+"。积分与意向指数分别计算。");
            for (JsonNode behavior:result.path("analysis").path("behaviors"))
                for (JsonNode e:behavior.path("evidence")) evidence(d,task,text(e,"quote"),text(e,"message_key"));
        }
        return d;
    }
    private static ObjectNode emotion(JsonNode task,JsonNode binding) {
        JsonNode analysis=task.path("emotion_analysis"),value=analysis.path("emotion_summary");
        boolean valid=analysis.isObject() && value.isObject() && value.has("text") && value.has("evidence");
        ObjectNode d=decision("emotion","情绪理解",state(task,"emotion_status",valid));
        if (valid) {
            String label=text(value,"text"),quote=text(value,"evidence");
            if (label.isEmpty()) d.put("conclusion","本轮情绪未形成有效结论");
            else if (quote.isEmpty() || grounded(task,quote,"")) {
                d.put("conclusion",label+(quote.isEmpty()?"（未记录明确情绪原话）":""));evidence(d,task,quote,text(binding,"through_message_key"));
            }
        }
        return d;
    }
    private static ObjectNode basic(JsonNode task,JsonNode binding) {
        JsonNode analysis=task.path("basic_info_analysis");
        boolean valid=analysis.isObject() && task.path("basic_info_binding").isObject();
        ObjectNode d=decision("basic_info","基础信息",state(task,"basic_info_status",valid));
        if (valid) {
            List<String> fields=new ArrayList<>();
            for (String field:List.of("address","gender","phone","diseases")) {
                JsonNode value=analysis.path(field);boolean found=false;
                if (value.isArray()) for (JsonNode item:value) found=evidence(d,task,text(item,"evidence"),text(binding,"through_message_key"))||found;
                else if (value.isObject()) found=evidence(d,task,text(value,"evidence"),text(binding,"through_message_key"));
                if(found)fields.add(BASIC_LABELS.get(field));
            }
            d.put("conclusion",fields.isEmpty()?"本轮未提取到新基础信息":"提取到"+String.join("、",fields)+"候选");
        }
        return d;
    }
    private static ObjectNode decision(String id,String label,String status) {
        ObjectNode result=JSON.createObjectNode().put("id",id).put("label",label).put("status",status);
        result.putNull("conclusion");result.putArray("evidence");result.putNull("rule");result.putNull("change");return result;
    }
    private static String state(JsonNode task,String field,boolean result) {
        String status=text(task,field);
        if(status.equals("failed"))return "failed";
        if(result)return "completed";
        if(status.equals("running"))return "running";
        if(status.equals("completed"))return "not_recorded";
        return Set.of("processing","queued","accepting","syncing").contains(text(task,"phase"))?"pending":"not_recorded";
    }
    private static String persistence(JsonNode task) {
        String status=text(task,"analysis_persistence_status");
        if(status.equals("saved")&&!savedReceipt(task))return "pending";
        return status.isEmpty()?"pending":status;
    }
    private static boolean savedReceipt(JsonNode task) {
        JsonNode receipt=task.path("analysis_writeback_receipt"),binding=effectiveBinding(task);
        if(!text(receipt,"persistence_status").equals("saved"))return false;
        for(String field:List.of("customer_id","conversation_id","profile_id","request_id","through_message_key","through_message_seq"))
            if(!receipt.hasNonNull(field)||!same(receipt.path(field),binding.path(field)))return false;
        return !receipt.hasNonNull("target_id")||same(receipt.path("target_id"),binding.path("target_id"));
    }
    private static JsonNode effectiveBinding(JsonNode task) {
        JsonNode binding=task.path("analysis_binding"),target=task.path("analysis_score_snapshot").path("target");
        if(binding.isObject() && !binding.hasNonNull("target_id") && !text(target,"repurchase_target_id").isEmpty()) {
            ObjectNode projected=binding.deepCopy();projected.set("target_id",target.path("repurchase_target_id").deepCopy());return projected;
        }
        return binding;
    }
    private static boolean evidence(ObjectNode decision,JsonNode task,String quote,String key) {
        if(!grounded(task,quote,key))return false;
        ObjectNode item=JSON.createObjectNode().put("quote",quote);
        if(!key.isEmpty())item.put("message_key",key);
        else if(text(task,"text").contains(quote))item.put("message_key",text(task.path("analysis_binding"),"through_message_key"));
        ArrayNode evidence=decision.withArray("evidence");
        if(!java.util.stream.StreamSupport.stream(evidence.spliterator(),false).anyMatch(item::equals)&&evidence.size()<8)evidence.add(item);
        return true;
    }
    private static boolean grounded(JsonNode task,String quote,String key) {
        if(quote.isBlank()||quote.codePointCount(0,quote.length())>4096)return false;
        if((key.isEmpty()||key.equals(text(task.path("analysis_binding"),"through_message_key")))&&text(task,"text").contains(quote))return true;
        for(JsonNode rows:List.of(task.path("concern_input").path("messages"),task.path("round_score_input").path("messages"),
                task.path("analysis_source").path("prior_messages"),task.path("purchase_intent_input").path("prior_messages")))
            for(JsonNode row:rows) {
                if(!Set.of("user","customer").contains(text(row,"role")))continue;
                String sourceKey=text(row,"message_key");if(sourceKey.isEmpty())sourceKey=text(row,"message_id");
                if(!key.isEmpty()&&!key.equals(sourceKey))continue;
                String source=text(row,"text");if(source.isEmpty())source=text(row,"content");
                if(source.contains(quote))return true;
            }
        return false;
    }
    private static String summary(JsonNode task,String intent,ObjectNode purchase,ObjectNode concern,String action) {
        List<String> sentences=new ArrayList<>();
        String currentQuote=text(task.path("concern_analysis").path("intent"),"evidence");
        if(!grounded(task,currentQuote,""))currentQuote="";
        String purchaseQuote=firstQuote(purchase),category=purchase.hasNonNull("conclusion")
                ?text(task.path("purchase_intent_analysis"),"category"):"";
        boolean purchaseCurrent=currentPurchaseEvidence(task,purchaseQuote);
        String reason=purchaseReason(category,purchaseCurrent?intent:purchaseQuote);
        if(!currentQuote.isEmpty()) {
            if(!purchaseQuote.isEmpty()&&!purchaseCurrent) {
                sentences.add("客户这轮说“"+currentQuote+"”"+(currentQuote.matches("(?s).*[。！？.!?]$")?"":"。"));
                sentences.add("结合此前“"+purchaseQuote+"”这句话，"+reason+"。");
            } else if(!reason.isEmpty())sentences.add("客户说“"+currentQuote+"”，"+reason+"。");
            else if(!intent.isEmpty())sentences.add("客户说“"+currentQuote+"”，本轮主要是在"+intent+"。");
        } else if(!purchaseQuote.isEmpty()) {
            sentences.add((purchaseCurrent?"客户说“":"客户此前说过“")+purchaseQuote+"”，"+reason+"。");
        } else if(!reason.isEmpty())sentences.add(reason+"。");

        if(text(concern,"status").equals("completed")) {
            for(JsonNode item:task.path("concern_analysis").path("concerns")) {
                String quote="";boolean current=false;
                for(JsonNode e:item.path("evidence"))
                    if(grounded(task,text(e,"quote"),text(e,"message_key"))){
                        quote=text(e,"quote");current=text(e,"message_key").isEmpty()?text(task,"text").contains(quote):
                                text(e,"message_key").equals(text(task.path("analysis_binding"),"through_message_key"));break;
                    }
                if(quote.isEmpty())continue;
                String explanation=switch(text(item,"state")) {
                    case "resolved"->"客户已明确表示先前的顾虑已经解决";
                    case "negated"->"客户在否认这项顾虑";
                    case "reported"->"这是转述他人的顾虑，不能据此认定客户本人也有相同顾虑";
                    default->current?"这句表达反映出客户仍有顾虑":"这项此前表达的顾虑仍未明确解除";
                };
                if(quote.equals(currentQuote)||quote.equals(purchaseQuote)) {
                    if(!text(item,"state").equals("active")||!category.equals("concern"))sentences.add(explanation+"。");
                } else sentences.add((current?"客户还说“":"客户此前说过“")+quote+"”，"+explanation+"。");
                break;
            }
        }

        if(sentences.isEmpty())return switch(text(task,"phase")) {
            case "review"->"本轮处理未完成，已有结果保留，可展开查看。";
            case "suggested"->"本轮销售建议已生成，未自动发送。";
            case "ready","syncing"->"本轮回复已生成。";
            case "failed"->text(task,"reply_text").isBlank()?"本轮回复未生成。":"本轮回复已生成，执行未完成。";
            case "visible"->"本轮处理已结束，详细分析未记录完整。";
            case "queued","accepting"->"已收到本轮客户消息，等待处理。";
            default->"正在处理本轮客户消息，分析结果生成后更新。";
        };
        // The intent agent's validated guidance is designed to be brief; the full sales suggestion remains in details.
        String guidance=text(task.path("purchase_intent_analysis"),"response_guidance");
        if(!category.isEmpty()&&text(purchase,"status").equals("completed")&&!guidance.isBlank()
                &&(purchaseCurrent||action.isBlank()))action=guidance;
        if(!action.isBlank()) {
            if(action.startsWith("建议"))action=action.substring(2);
            sentences.add("接下来建议"+action+(action.endsWith("。")||action.endsWith("！")||action.endsWith("？")?"":"。"));
        } else sentences.add(Set.of("processing","generating","queued","accepting","syncing").contains(text(task,"phase"))
                ?"下一步建议还在生成中。":"本轮尚未形成可用的下一步建议。");
        return String.join("",sentences);
    }
    private static String firstQuote(JsonNode decision) {
        for(JsonNode e:decision.path("evidence"))if(!text(e,"quote").isBlank())return text(e,"quote");
        return "";
    }
    private static boolean currentPurchaseEvidence(JsonNode task,String quote) {
        JsonNode sources=task.path("purchase_intent_analysis").path("evidence_source");
        if(sources.isArray()&&!sources.isEmpty()) {
            for(JsonNode source:sources)if(source.path("current").asBoolean())return true;
            return false;
        }
        return !quote.isEmpty()&&text(task,"text").contains(quote);
    }
    private static String purchaseReason(String category,String intent) {
        return switch(category) {
            case "consultation"->"目前主要是在了解"+(intent.contains("链接")||intent.contains("入口")||intent.contains("渠道")?"购买方式":
                    intent.contains("价格")||intent.contains("询价")||intent.contains("多少钱")?"价格":intent.contains("规格")?"商品规格":"相关信息")+"，还没有明确表示要买";
            case "concern"->"当前仍有购买顾虑，需要先了解具体担忧";
            case "conditional"->"购买意愿带有明确前提，目前还不能确认这个前提已满足";
            case "purchase_exploration"->"已经在了解实际购买方式，购买决定尚未明确";
            case "explicit_purchase"->"已经明确表示想买，具体购买安排还没有确认";
            case "purchase_details"->"已经明确要买，并谈到了具体购买安排";
            case "declined"->"已经明确表示本次不购买，需要尊重这个决定";
            case "postponed"->"已经明确暂缓这次购买，需要保留暂缓的决定";
            case "order_report"->"是在反馈自己已经下单，订单是否成立仍需核对业务记录";
            case "payment_report"->"是在反馈自己已经付款，支付结果仍需核对业务记录";
            case "unknown"->"这轮表达还不足以判断购买态度";
            default->"";
        };
    }
    private static void nullable(ObjectNode node,String field,String value){if(value==null||value.isBlank())node.putNull(field);else node.put(field,value);}
    private static String text(JsonNode node,String field){JsonNode value=node.path(field);return value.isTextual()?value.asText():"";}
    private static String number(JsonNode node){return node.decimalValue().stripTrailingZeros().toPlainString();}
    private static boolean same(JsonNode a,JsonNode b){return a.isNumber()&&b.isNumber()?a.decimalValue().compareTo(b.decimalValue())==0:a.equals(b);}
}
