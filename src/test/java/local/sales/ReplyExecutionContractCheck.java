package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Production orchestration with injected model results and an isolated business HTTP API. */
public final class ReplyExecutionContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final String CUSTOMER_TEXT="我叫基础标记，情绪标记，我想了解商品，多少钱";
    private static final Set<String> TERMINAL=Set.of("visible","suggested","failed","superseded","review","cancelled");
    private static ObjectNode obj(Object...values) {
        ObjectNode result=JSON.createObjectNode();
        for(int i=0;i<values.length;i+=2)result.set((String)values[i],JSON.valueToTree(values[i+1]));
        return result;
    }
    private static void check(boolean ok,String why) {if(!ok)throw new AssertionError(why);}

    public static void main(String[] args)throws Exception {
        factorsAndPersistence();
        auxiliaryPersistence();
        humanSuggestions();
        revisionBoundaries();
        deliveryCoverageBoundaries();
        realFailures();
        System.out.println("ReplyExecutionContractCheck passed: complete current factors, raw projection isolation, persistence failure isolation, HUMAN suggestions, revision coalescing/commit boundary, idempotency, and no fabricated reply on real failure.");
    }

    private static void factorsAndPersistence()throws Exception {
        try(Fixture f=new Fixture()) {
            f.send("complete",CUSTOMER_TEXT);JsonNode first=f.done("complete");
            f.sent(first,"complete");
            check(first.path("analysis_persistence_status").asText().equals("saved"),"normal complete replacement is independently confirmed: "+first.path("side_effect_errors")+" / "+first.path("reply_factors"));
            JsonNode command=f.replyCommands.get("complete"),context=command.path("context");
            check(command.path("action").asText().equals("reply_prepared"),"actual joined reply uses prepare/reply_prepared boundary");
            for(String factor:new String[]{"basic_info","emotion","purchase_intent","concern","round_score"}) {
                JsonNode value=context.path("analyses").path(factor);
                check(value.isObject()&&value.path("raw_text").isTextual()&&!value.path("raw_text").asText().isBlank(),"actual reply receives current public raw output: "+factor+" / "+value);
                check(value.has("value")&&value.path("projection_status").asText().equals("available"),"actual reply receives current projected factor: "+factor+" / "+value);
            }
            check(context.path("analyses").path("basic_info").toString().contains("基础标记"),"current basic information reaches reply");
            check(context.path("analyses").path("emotion").toString().contains("情绪指导标记"),"current emotion reaches reply");
            check(context.path("analyses").path("purchase_intent").toString().contains("意向指导标记"),"current purchase intent reaches reply");
            check(context.path("analyses").path("concern").toString().contains("顾虑建议标记"),"current concern reaches reply");
            check(context.path("analyses").path("round_score").toString().contains("评分标记"),"current scoring evidence reaches reply");
            check(context.path("profile_snapshot").isObject()&&!context.path("profile_snapshot").isEmpty(),"actual profile snapshot reaches reply");
            check(context.path("sop").toString().contains("SOP投影标记")&&context.path("sop").toString().contains("SOP原始标记"),"current SOP intake and projection reach reply");
            check(context.path("business_facts").toString().contains("商品标记")&&context.path("catalog").isObject()
                    &&context.path("catalog").toString().contains("素材标记"),"catalog and authoritative business facts reach reply");
            check(context.path("unanswered_customer_messages").size()==1&&context.path("delivered_advisor_messages").isArray(),"reply receives original unanswered inputs and delivery history");
            long revision=f.customer().path("input_revision").asLong();int replies=f.replyCalls.get();
            JsonNode duplicate=f.send("complete",CUSTOMER_TEXT);
            check(duplicate.equals(f.receiptsByRequest.get("complete"))&&f.customer().path("input_revision").asLong()==revision
                    &&f.replyCalls.get()==replies,"duplicate request preserves original receipt, input revision and execution");

            f.rejectAnalysis.set(422);int before=f.aiSends.get(),posts=f.analysisPosts.get();
            f.send("save-rejected",CUSTOMER_TEXT);JsonNode rejected=f.done("save-rejected");f.sent(rejected,"save-rejected");
            check(rejected.path("analysis_persistence_status").asText().equals("failed")&&f.aiSends.get()==before+1
                    &&f.analysisPosts.get()==posts+1,"analysis 422 is one independent failed attempt and original answer sends once");
            f.rejectAnalysis.set(0);f.tamperReadback.set(true);before=f.aiSends.get();
            f.send("readback-rejected",CUSTOMER_TEXT);JsonNode mismatch=f.done("readback-rejected");f.sent(mismatch,"readback-rejected");
            check(mismatch.path("analysis_persistence_status").asText().equals("failed")&&f.aiSends.get()==before+1,"readback mismatch remains failed without rejecting generated body");
            f.tamperReadback.set(false);

            for(String factor:new String[]{"basic_info","emotion","purchase_intent","concern","round_score"}) {
                f.invalidFactor.set(factor);before=f.aiSends.get();String id="raw-"+factor;
                f.send(id,CUSTOMER_TEXT);JsonNode rawJob=f.done(id);f.sent(rawJob,id);
                JsonNode raw=f.replyCommands.get(id).path("context").path("analyses").path(factor);
                check(raw.path("raw_text").asText().equals("公开原始标记-"+factor)&&raw.path("projection_status").asText().equals("unavailable"),"unprojectable current analysis remains public raw input: "+factor+" / "+raw);
                check(f.aiSends.get()==before+1,"projection error does not reject body: "+factor);
            }
            f.invalidFactor.set("");f.invalidMetadata.set(true);before=f.aiSends.get();
            f.send("metadata-invalid",CUSTOMER_TEXT);f.sent(f.done("metadata-invalid"),"metadata-invalid");
            check(f.aiSends.get()==before+1,"optional SOP/AgentState projection failure leaves public reply intact");
            f.invalidMetadata.set(false);f.failDelivery.set(true);
            f.send("delivery-bookkeeping-failed",CUSTOMER_TEXT);f.sent(f.done("delivery-bookkeeping-failed"),"delivery-bookkeeping-failed");
            f.send("after-bookkeeping-failed",CUSTOMER_TEXT);f.sent(f.done("after-bookkeeping-failed"),"after-bookkeeping-failed");
            f.failDelivery.set(false);
            var journalField=HarnessServer.class.getDeclaredField("eventJournal");journalField.setAccessible(true);
            EventJournal journal=(EventJournal)journalField.get(f.app);
            before=f.aiSends.get();journal.observe(row->{throw new IllegalStateException("synthetic log fault");});
            try {
                f.send("journal-failed",CUSTOMER_TEXT);f.sent(f.done("journal-failed"),"journal-failed");
                check(f.aiSends.get()==before+1,"host and native observer logging failure does not reject the original public answer");
            }finally {journal.observe(null);}
            f.healthy();
        }
    }

    private static void auxiliaryPersistence()throws Exception {
        for(String stage:new String[]{"basic","emotion"})try(Fixture f=new Fixture()) {
            f.rejectAuxiliary.set(stage);
            String id="auxiliary-"+stage;f.send(id,CUSTOMER_TEXT);JsonNode task=f.done(id);f.sent(task,id);
            String factor=stage.equals("basic")?"basic_info":"emotion";
            check(task.path(factor+"_persistence_status").asText().equals("failed"),"actual auxiliary write rejection is recorded: "+factor+" / "+task);
            check(f.replyCommands.get(id).path("context").path("analyses").path(factor).path("projection_status").asText().equals("available"),"unsaved current analysis still reaches actual reply: "+factor);
            check(task.path("round_score_input").path("current_analyses").path(factor).path("value").isObject(),"scoring also receives current unsaved analysis: "+factor);
            check(f.aiSends.get()==1,"auxiliary rejection sends generated body once: "+factor);f.healthy();
        }
    }

    private static void humanSuggestions()throws Exception {
        try(Fixture f=new Fixture()) {
            f.mode("HUMAN");long answered=f.customer().path("customer_answered_through_seq").asLong();
            f.send("human-one",CUSTOMER_TEXT);JsonNode first=f.done("human-one");
            check(first.path("phase").asText().equals("suggested")&&f.call("GET","analysis/status",null).path("reply").path("reply_status").asText().equals("suggested")
                    &&f.aiSends.get()==0,"HUMAN keeps generated answer as sales suggestion");
            f.send("human-two","改成两个疗程，是给我父亲用");JsonNode second=f.done("human-two");
            check(second.path("phase").asText().equals("suggested")&&f.replyCommands.containsKey("human-two")&&f.aiSends.get()==0,"HUMAN continues producing new suggestions");
            JsonNode customer=f.customer();
            check(customer.path("customer_answered_through_seq").asLong()==answered
                    &&customer.path("panel_suggested_through_seq").asLong()==second.path("through_seq").asLong(),"sales suggestion coverage does not mark customer inputs answered");
            check(f.replyCommands.get("human-two").path("context").path("unanswered_customer_messages").size()==2,"HUMAN retains complete unanswered input history");
            f.mode("AUTO");check(f.aiSends.get()==0,"returning to AUTO does not publish historical suggestions");
            f.send("new-auto",CUSTOMER_TEXT);f.sent(f.done("new-auto"),"new-auto");check(f.aiSends.get()==1,"new AUTO input publishes its own generated reply once");

            f.blockReply("mode-change");f.send("mode-change",CUSTOMER_TEXT);f.awaitReply();f.mode("HUMAN");f.releaseReply();
            JsonNode switched=f.done("mode-change");
            check(switched.path("phase").asText().equals("suggested")&&f.aiSends.get()==1,"AUTO to HUMAN during generation retains sales answer and stops customer delivery");
            publicSuggestion(f,"mode-change");f.mode("AUTO");publicSuggestion(f,"mode-change");
            check(f.aiSends.get()==1,"returning to AUTO never sends the in-flight HUMAN suggestion");
            f.healthy();
        }
        try(Fixture f=new Fixture()) {
            f.holdAnalysis.set(true);f.send("ready-mode-change",CUSTOMER_TEXT);
            check(f.analysisEntered.await(8,TimeUnit.SECONDS),"generated answer is ready while analysis save waits");
            JsonNode ready=f.customer().path("jobs").path("ready-mode-change");
            check(ready.path("phase").asText().equals("ready")&&ready.path("generated_reply").path("text").asText().equals(f.body("ready-mode-change")),"sales answer already exists before mode change");
            try {
                // A separate authenticated client models a real upstream mode change while this gateway awaits its save response.
                BusinessGateway controlClient=new BusinessGateway(f.temp.resolve("auth.json"),"fixture-token",f.temp.resolve("control-client-receipts.json"));
                controlClient.businessReception("1",obj("reception_mode","HUMAN","expected_control_version",f.control.get(),"reason","isolated concurrent upstream takeover"));
            }finally {f.releaseAnalysis.countDown();}
            JsonNode task=f.done("ready-mode-change");
            check(task.path("phase").asText().equals("suggested")&&f.aiSends.get()==0,"HUMAN transition after generation retains suggestion without customer delivery");
            publicSuggestion(f,"ready-mode-change");f.mode("AUTO");publicSuggestion(f,"ready-mode-change");
            check(f.aiSends.get()==0,"AUTO never automatically publishes historical ready-mode suggestion");f.healthy();
        }
    }

    private static void publicSuggestion(Fixture f,String request)throws Exception {
        JsonNode status=f.call("GET","analysis/status",null),reply=status.path("reply"),generated=status.path("generated_reply");
        check(generated.path("text").asText().equals(f.body(request))&&generated.path("request_id").asText().equals(request),"public sales projection keeps exact latest suggestion: "+request);
        check(generated.path("control_version").equals(reply.path("control_version"))&&reply.path("control_version").asLong()==f.control.get(),"sales suggestion uses authoritative current control version: "+request);
        check(generated.path("generation_control_version").isIntegralNumber(),"generation control provenance is preserved: "+request);
        for(JsonNode text:f.officialAiTexts())check(!text.asText().equals(f.body(request)),"sales-only suggestion never appears in customer history: "+request);
    }

    private static void revisionBoundaries()throws Exception {
        try(Fixture f=new Fixture()) {
            f.blockReply("old");f.send("old","一个疗程多少钱");f.awaitReply();
            long firstRevision=f.customer().path("input_revision").asLong();
            f.send("latest","改成两个疗程，是给我父亲用");f.releaseReply();
            JsonNode latest=f.done("latest");f.sent(latest,"latest");JsonNode old=f.done("old");
            check(f.returnedReplies.contains("old"),"uncancellable old model really returned public text after supersession");
            check(old.path("phase").asText().equals("superseded"),"new input supersedes every unpublished prior result");
            check(f.customer().path("input_revision").asLong()==firstRevision+1&&latest.path("input_revision").asLong()==firstRevision+1,"input version increments once per original customer message");
            ArrayNode unanswered=(ArrayNode)f.replyCommands.get("latest").path("context").path("unanswered_customer_messages");
            check(unanswered.size()==2&&unanswered.get(0).toString().contains("一个疗程多少钱")&&unanswered.get(1).toString().contains("改成两个疗程，是给我父亲用"),"latest input preserves both originals in order");
            check(!unanswered.get(0).path("message_id").asText().isBlank()&&!unanswered.get(1).path("message_id").asText().isBlank()
                    &&unanswered.get(0).path("seq").asLong()<unanswered.get(1).path("seq").asLong(),"coalesced inputs retain message identity and sequence");
            check(f.aiSends.get()==1&&f.officialAiTexts().size()==1&&f.officialAiTexts().get(0).asText().equals(f.body("latest")),"late old answer never appears as a customer message");
            f.healthy();
        }
        try(Fixture f=new Fixture()) {
            f.holdAnalysis.set(true);f.send("ready-old","一个疗程多少钱");
            check(f.analysisEntered.await(8,TimeUnit.SECONDS),"old complete body waits in ready before formal submission");
            check(f.customer().path("jobs").path("ready-old").path("phase").asText().equals("ready"),"the old body has genuinely been generated");
            var coordinatorMethod=HarnessServer.class.getDeclaredMethod("businessCoordinator",String.class);coordinatorMethod.setAccessible(true);
            Object coordinator=coordinatorMethod.invoke(f.app,"1");AtomicReference<Throwable> sendError=new AtomicReference<>();
            Thread next=new Thread(()->{try {f.send("ready-latest","改成两个疗程，是给我父亲用");}catch(Throwable failure){sendError.set(failure);}},"fixture-ready-new-input");
            next.start();
            try {
                boolean ownsSubmissionBoundary=false;long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(6);
                while(System.nanoTime()<deadline&&!ownsSubmissionBoundary) {
                    var infos=java.lang.management.ManagementFactory.getThreadMXBean().getThreadInfo(new long[]{next.threadId()},true,true);
                    if(infos[0]!=null)for(var monitor:infos[0].getLockedMonitors())
                        if(monitor.getIdentityHashCode()==System.identityHashCode(coordinator))ownsSubmissionBoundary=true;
                    if(!ownsSubmissionBoundary)Thread.sleep(10);
                }
                check(ownsSubmissionBoundary,"new input owns the conversation boundary before old ready body can submit");
            }finally {f.releaseAnalysis.countDown();next.join(8000);}
            check(!next.isAlive()&&sendError.get()==null,"new original input was accepted without loss: "+sendError.get());
            f.sent(f.done("ready-latest"),"ready-latest");
            check(f.done("ready-old").path("phase").asText().equals("superseded"),"ready old body becomes superseded");
            check(f.aiSends.get()==1&&f.replyCommands.get("ready-latest").path("context").path("unanswered_customer_messages").size()==2,"ready-stage coalescing publishes only the new combined answer");f.healthy();
        }
        try(Fixture f=new Fixture()) {
            f.holdSend.set(true);f.send("committed",CUSTOMER_TEXT);
            check(f.sendEntered.await(8,TimeUnit.SECONDS),"first body reached formal send commit");
            ExecutorService client=Executors.newSingleThreadExecutor();
            try {
                var next=client.submit(()->f.send("after-commit","第二条补充消息"));
                f.releaseSend.countDown();next.get(8,TimeUnit.SECONDS);
                f.sent(f.done("committed"),"committed");f.sent(f.done("after-commit"),"after-commit");
            }finally {f.releaseSend.countDown();client.shutdownNow();}
            check(f.aiSends.get()==2&&f.officialAiTexts().size()==2,"new input after formal commit creates a second round");
            check(f.replyCommands.get("after-commit").path("context").path("unanswered_customer_messages").size()==1,"committed inputs are excluded from the next unanswered set");
            check(f.officialAiTexts().get(0).asText().equals(f.body("committed"))&&f.officialAiTexts().get(1).asText().equals(f.body("after-commit")),"submitted body remains unchanged and ordered");
            f.healthy();
        }
    }

    private static void realFailures()throws Exception {
        try(Fixture f=new Fixture()) {
            f.emptyReply.set(true);f.send("empty",CUSTOMER_TEXT);JsonNode empty=f.done("empty");
            check(empty.path("phase").asText().equals("failed")&&f.aiSends.get()==0&&f.officialAiTexts().isEmpty(),"empty public output creates no replacement customer message");
            check(!empty.hasNonNull("reply_text")&&!empty.has("generated_reply"),"missing public text remains JSON null and never becomes a generated literal-null answer");
            f.emptyReply.set(false);f.failModel.set(true);f.send("model-failed",CUSTOMER_TEXT);JsonNode failed=f.done("model-failed");
            check(failed.path("phase").asText().equals("failed")&&f.aiSends.get()==0,"actual model exception may leave customer unanswered");
            f.failModel.set(false);f.rejectSend.set(503);f.send("channel-failed",CUSTOMER_TEXT);JsonNode channel=f.done("channel-failed");
            check(channel.path("phase").asText().equals("failed")&&f.officialAiTexts().isEmpty()&&!channel.has("sync_receipt"),"actual channel failure has no fabricated sent record or fallback body");
            f.healthy();
        }
    }

    private static void deliveryCoverageBoundaries()throws Exception {
        try(Fixture f=new Fixture()) {
            f.holdSend.set(true);f.send("coverage-first","客户1：一个疗程多少钱");
            check(f.sendEntered.await(8,TimeUnit.SECONDS),"first reply was committed for customer input 1");
            try {
                BusinessGateway external=new BusinessGateway(f.temp.resolve("auth.json"),"fixture-token",f.temp.resolve("external-inbound-receipts.json"));
                external.businessSend("1",obj("conversation_id","10","client_message_id","external-customer-two","text","客户2：改成两个疗程"),1);
                check(f.seq.get()==2,"second original customer input arrives before the committed AI receipt");
            }finally {f.releaseSend.countDown();}
            JsonNode first=f.done("coverage-first");f.sent(first,"coverage-first");
            check(first.path("through_seq").asLong()==1&&first.path("sync_receipt").path("seq").asLong()==3,"known AI message 3 covers only customer input 1");
            f.send("coverage-latest","客户4：是给我父亲用");f.sent(f.done("coverage-latest"),"coverage-latest");
            JsonNode inputs=f.replyCommands.get("coverage-latest").path("context").path("unanswered_customer_messages");
            check(inputs.size()==2&&inputs.get(0).path("seq").asLong()==2&&inputs.get(1).path("seq").asLong()==4,"AI message sequence does not consume intervening unanswered customer input 2");
            check(inputs.get(0).toString().contains("客户2：改成两个疗程")&&inputs.get(1).toString().contains("客户4：是给我父亲用"),"next reply retains both exact unanswered originals after the interleaved formal receipt");
            f.healthy();
        }
    }

    static final class Fixture implements AutoCloseable {
        final Path temp=Files.createTempDirectory("reply-execution-check-"),store=temp.resolve("harness.json");
        final ObjectNode target=obj("repurchase_target_id","T","version_no",1,"core_product_id","P","cycle_product_id","P",
                "products",new JsonNode[]{obj("product_id","P","name","商品标记","specification","1瓶")});
        final ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,
                "repurchase_target_id","T","target_snapshot",target,"orders",new JsonNode[0],"display_name","画像标记");
        final ObjectNode customerInfo=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1",
                "initial_scene","FIRST_CONSULTATION","display_name","画像标记","diseases",new JsonNode[0]);
        final ObjectNode syncContext=obj("profile_id","p1","profile_version",1,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key",null);
        final ObjectNode dynamics=obj("profile_id","p1","sync_context",syncContext,"analysis_status","NOT_ANALYZED","repurchase_target",target,
                "initial_stage","LV1","current_stage","LV1","current_round_score",30,"customer_states",new String[0],"concern",null,"intent",null,
                "ai_action_suggestion",null,"recommended_script",null,"emotion_score",null,"purchase_intent_score",null,"predicted_repurchase_rate",null);
        final ArrayNode messages=JSON.createArrayNode();
        final Object upstreamLock=new Object();
        final AtomicInteger seq=new AtomicInteger(),control=new AtomicInteger(1),analysisPosts=new AtomicInteger(),aiSends=new AtomicInteger(),replyCalls=new AtomicInteger();
        final AtomicInteger rejectAnalysis=new AtomicInteger(),rejectSend=new AtomicInteger();
        final AtomicReference<String> upstreamMode=new AtomicReference<>("AUTO"),invalidFactor=new AtomicReference<>(""),blockedRequest=new AtomicReference<>(""),protocolFault=new AtomicReference<>(""),rejectAuxiliary=new AtomicReference<>("");
        final AtomicReference<Throwable> fixtureError=new AtomicReference<>();
        final AtomicBoolean tamperReadback=new AtomicBoolean(),invalidMetadata=new AtomicBoolean(),emptyReply=new AtomicBoolean(),failModel=new AtomicBoolean(),failDelivery=new AtomicBoolean(),holdSend=new AtomicBoolean(),holdAnalysis=new AtomicBoolean();
        final Map<String,JsonNode> upstreamReceipts=new ConcurrentHashMap<>(),receiptsByRequest=new ConcurrentHashMap<>(),replyCommands=new ConcurrentHashMap<>(),prepareCommands=new ConcurrentHashMap<>();
        final Set<String> returnedReplies=ConcurrentHashMap.newKeySet();
        volatile CountDownLatch replyEntered=new CountDownLatch(1),replyRelease=new CountDownLatch(1);
        final CountDownLatch sendEntered=new CountDownLatch(1),releaseSend=new CountDownLatch(1);
        final CountDownLatch analysisEntered=new CountDownLatch(1),releaseAnalysis=new CountDownLatch(1);
        final ExecutorService serverPool=Executors.newCachedThreadPool();
        final HttpServer upstream=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        final BusinessGateway gateway;
        @FunctionalInterface interface AppFactory {HarnessServer create()throws IOException;}
        final AppFactory factory;
        HarnessServer app;

        Fixture()throws Exception {
            dynamics.set("sync_context",syncContext);dynamics.set("repurchase_target",target);profile.set("target_snapshot",target);
            upstream.createContext("/",this::handle);upstream.setExecutor(serverPool);upstream.start();
            Path auth=temp.resolve("auth.json");Files.writeString(auth,obj("base_url","http://127.0.0.1:"+upstream.getAddress().getPort()).toString());
            gateway=new BusinessGateway(auth,"fixture-token",temp.resolve("receipts.json"));
            HarnessServer.ReplyRunner basic=(a,b,id,prompt)->{
                if(invalidFactor.get().equals("basic_info"))return "公开原始标记-basic_info";
                String text=current(prompt);
                return obj("address",text.contains("我叫基础标记")?obj("value","基础标记","status","asserted","evidence","我叫基础标记","kind","self_reported_name"):null,
                        "gender",null,"phone",null,"diseases",new JsonNode[0]).toString();
            };
            HarnessServer.ReplyRunner emotion=(a,b,id,prompt)->invalidFactor.get().equals("emotion")?"公开原始标记-emotion":obj("emotion_summary",obj("text","平静","evidence",current(prompt)),"confidence",.9,"response_guidance","情绪指导标记").toString();
            HarnessServer.ReplyRunner purchase=(a,b,id,prompt)->invalidFactor.get().equals("purchase_intent")?"公开原始标记-purchase_intent":obj("purchase_intent_score",20,"category","consultation","evidence",current(prompt),"response_guidance","意向指导标记").toString();
            ConcernAnalysisAgent.Runner concern=input->invalidFactor.get().equals("concern")?"公开原始标记-concern":obj("intent",obj("text","顾虑意图标记","evidence",input.path("current_message").path("text")),"concerns",new JsonNode[0],"ai_action_suggestion",obj("text","顾虑建议标记","material_keys",new String[0])).toString();
            RoundScoreAgent.Runner score=input->{
                if(invalidFactor.get().equals("round_score"))return "公开原始标记-round_score";
                if(!input.path("previous_ledger").path("facts").isEmpty()||!input.path("current_message").path("text").asText().contains("多少钱"))return obj("behaviors",new JsonNode[0],"state_signals",new JsonNode[0]).toString();
                ArrayNode evidence=JSON.createArrayNode().add(obj("message_key",input.path("current_message").path("message_key"),"quote","多少钱"));
                return obj("behaviors",new JsonNode[]{obj("name","主动问价","fact","评分标记：客户询问当前商品价格","fact_key","当前目标商品的本次购买决定","relationship","新事实","related_fact_ref",null,"evidence",evidence)},"state_signals",new JsonNode[0]).toString();
            };
            HarnessServer.ReplyRunner unused=(a,b,c,d)->{throw new AssertionError("legacy reply runner was invoked");};
            factory=()->new HarnessServer(gateway,store,unused,emotion,purchase,concern,basic,score,this::reception);
            try {app=factory.create();}catch(Exception|Error failure){upstream.stop(0);serverPool.shutdownNow();throw failure;}
        }

        private static String current(String prompt) {
            try {return JSON.readTree(prompt.substring(prompt.indexOf('{'))).path("new_customer_message").asText();}
            catch(Exception invalid){throw new IllegalArgumentException("fixture prompt is missing original customer message",invalid);}
        }
        String body(String id){return " \n正式答复-"+id+"？？ https://example.test/product?a=1&b=2 \n";}
        JsonNode send(String id,String text)throws Exception {
            JsonNode receipt=call("POST","customer-messages",obj("client_message_id",id,"conversation_id","10","text",text));
            receiptsByRequest.putIfAbsent(id,receipt.deepCopy());return receipt;
        }
        JsonNode call(String method,String operation,JsonNode body)throws Exception {return app.dispatch(method,"/api/business/customers/1/"+operation,Map.of(),body==null?obj():body);}
        JsonNode customer()throws Exception {return HarnessStateStore.read(store).path("business_customers").elements().next();}
        JsonNode done(String id)throws Exception {
            long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(15);JsonNode last=obj();
            while(System.nanoTime()<deadline) {
                healthy();if(Files.exists(store)){last=customer().path("jobs").path(id);if(TERMINAL.contains(last.path("phase").asText()))return last;}
                Thread.sleep(20);
            }
            throw new AssertionError("unfinished "+id+": "+last);
        }
        void sent(JsonNode task,String id)throws Exception {
            check(task.path("phase").asText().equals("visible"),"formal reply completed: "+id+" / "+task);
            check(task.path("reply_text").asText().equals(body(id)),"generated body remains exact: "+id);
            JsonNode publicReply=call("GET","analysis/status",null).path("reply");
            if(publicReply.path("request_id").asText().equals(id))check(publicReply.path("reply_status").asText().equals("sent"),"public reply status confirms formal delivery: "+id);
        }
        void mode(String value)throws Exception {
            JsonNode current=call("GET","messages",null);
            call("PATCH","reception",obj("reception_mode",value,"expected_control_version",current.path("control_version"),"reason","isolated fixture mode change"));
        }
        void blockReply(String id){blockedRequest.set(id);replyEntered=new CountDownLatch(1);replyRelease=new CountDownLatch(1);}
        void awaitReply()throws Exception {check(replyEntered.await(8,TimeUnit.SECONDS),"reply entered deterministic fixture barrier");}
        void releaseReply(){replyRelease.countDown();}
        void reopen()throws IOException {app.shutdown();app=factory.create();}
        void healthy(){check(fixtureError.get()==null,"isolated upstream assertion: "+fixtureError.get());}
        ArrayNode officialAiTexts() {
            synchronized(upstreamLock) {
                ArrayNode result=JSON.createArrayNode();for(JsonNode row:messages)if(row.path("sender_type").asInt()==3)result.add(row.path("content").path("text"));return result;
            }
        }

        private ObjectNode reception(ObjectNode command)throws Exception {
            String action=command.path("action").asText(),id=command.path("binding").path("request_id").asText();
            if(action.equals("prepare")) {
                prepareCommands.put(id,command.deepCopy());
                if(protocolFault.get().equals("prepare-throw"))throw new IOException("isolated prepare model failure");
            }
            if(action.equals("reply_prepared")) {
                replyCalls.incrementAndGet();replyCommands.put(id,command.deepCopy());
                if(blockedRequest.get().equals(id)) {
                    CountDownLatch release=replyRelease;replyEntered.countDown();
                    // Simulate a provider that cannot cancel an already running request.
                    long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(12);boolean released=false;
                    while(System.nanoTime()<deadline&&!released)try{released=release.await(50,TimeUnit.MILLISECONDS);}catch(InterruptedException ignored){}
                    if(!released) {
                        AssertionError failure=new AssertionError("fixture releases uncancellable reply");fixtureError.compareAndSet(null,failure);
                        throw new IOException("fixture reply barrier expired",failure);
                    }
                }
                if(failModel.get())throw new IOException("isolated actual model failure");
            }
            if(action.equals("delivered")&&failDelivery.get())throw new IOException("isolated SOP bookkeeping failure");
            JsonNode source=action.equals("reply_prepared")?command.path("prepared"):command.path("saved");
            String sop=command.path("sop_id").asText("first_consultation"),run=source.path("sop_run_id").asText("fixture-sop-run");
            ObjectNode result=obj("engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","version","reception-v1",
                    "binding",command.path("binding"),"sop_id",sop,"sop_version",command.path("sop_version").asText("1"),"sop_run_id",run,
                    "run_state",obj("id",run,"status","waiting","state",obj()),"projection",obj("pending_question","duration","marker","SOP投影标记"),
                    "analysis",obj("fields",obj(),"optional_question",null,"marker","SOP原始标记"),"analysis_raw","SOP原始标记",
                    "agent_state",obj("fixture_memory",id),"metadata",obj("errors",new JsonNode[0]),
                    "reply_text",action.equals("prepare")||emptyReply.get()?null:body(id));
            if(action.equals("prepare"))result.put("prepared_version","reception-prepare-v1").set("prepared_binding",command.path("binding").deepCopy());
            if(action.equals("reply_prepared")) {
                result.put("reply_result_version","plaintext-v1");
                if(invalidMetadata.get()) {result.putNull("projection");result.put("agent_state","invalid optional state");}
            }
            if(action.equals("prepare")) {
                ObjectNode binding=(ObjectNode)result.path("binding");
                switch(protocolFault.get()) {
                    case "scope" -> binding.put("scope","different host scope");
                    case "request" -> binding.put("request_id","different request");
                    case "watermark" -> binding.put("through_seq",99999);
                    case "protocol-version" -> result.put("sdk_version","different SDK protocol");
                    default -> {}
                }
            }
            if(protocolFault.get().equals("sop-version"))result.put("sop_version",999);
            if(action.equals("reply_prepared"))returnedReplies.add(id);
            // Exercise the same JSON boundary as the Python subprocess instead
            // of preserving the host's in-memory numeric node types.
            return (ObjectNode)JSON.readTree(result.toString());
        }

        private void handle(HttpExchange exchange)throws IOException {
            try {
                String path=exchange.getRequestURI().getPath(),method=exchange.getRequestMethod();
                JsonNode body=method.equals("GET")?obj():JSON.readTree(exchange.getRequestBody());
                if(path.equals("/conversation/message/sync")&&body.path("sender_type").asInt()==3&&holdSend.compareAndSet(true,false)) {
                    sendEntered.countDown();check(releaseSend.await(10,TimeUnit.SECONDS),"fixture releases committed send");
                }
                if(path.equals("/customer/realtime-dynamics/1")&&holdAnalysis.compareAndSet(true,false)) {
                    analysisEntered.countDown();check(releaseAnalysis.await(10,TimeUnit.SECONDS),"fixture releases analysis persistence attempt");
                }
                JsonNode data=obj();int status=200;
                synchronized(upstreamLock) {
                    if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","fixture employee");
                    else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
                    else if(path.equals("/customer/1")) {
                        if(method.equals("PATCH")) {
                            if(rejectAuxiliary.get().equals("basic"))status=422;
                            else body.fields().forEachRemaining(field->customerInfo.set(field.getKey(),field.getValue()));
                        }
                        data=customerInfo.deepCopy();
                    }else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",upstreamMode.get(),"control_version",control.get(),"last_message_seq",seq.get());
                    else if(path.equals("/conversation/reception/10")) {
                        if(body.path("expected_control_version").asInt()!=control.get())status=409;
                        else {
                            boolean changed=!upstreamMode.get().equals(body.path("reception_mode").asText());
                            upstreamMode.set(body.path("reception_mode").asText());if(changed)control.incrementAndGet();syncContext.put("control_version",control.get());
                            data=obj("reception_mode",upstreamMode.get(),"control_version",control.get(),"changed",changed);
                        }
                    }else if(path.equals("/customer-profile/p1")) {
                        if(method.equals("PATCH")) {
                            if(rejectAuxiliary.get().equals("emotion"))status=422;
                            else if(!body.path("expected_version").equals(profile.path("version_no")))status=409;
                            else {profile.set("emotion_summary",body.path("emotion_summary"));profile.put("version_no",profile.path("version_no").asInt()+1);syncContext.set("profile_version",profile.path("version_no"));}
                        }
                        data=profile.deepCopy();
                    }else if(path.equals("/conversation/messages/10")) {
                        long before=Long.MAX_VALUE;int limit=50;String query=exchange.getRequestURI().getRawQuery();
                        if(query!=null)for(String part:query.split("&")) {
                            String[] pair=part.split("=",2);
                            if(pair[0].equals("before_seq"))before=Long.parseLong(pair[1]);
                            if(pair[0].equals("limit"))limit=Integer.parseInt(pair[1]);
                        }
                        ArrayNode items=JSON.createArrayNode();boolean more=false;
                        for(int i=messages.size()-1;i>=0;i--)if(messages.get(i).path("seq").asLong()<before) {
                            if(items.size()==limit){more=true;break;}items.add(messages.get(i));
                        }
                        data=obj("items",items,"has_more",more,"next_before_seq",more?items.get(items.size()-1).path("seq"):null);
                    }else if(path.equals("/conversation/message/sync")) {
                        String key=body.path("message_key").asText();data=upstreamReceipts.get(key);
                        if(body.path("sender_type").asInt()==3&&rejectSend.get()!=0)status=rejectSend.get();
                        else if(data==null) {
                            int n=seq.incrementAndGet();
                            messages.add(obj("conversation_id","10","message_id","m"+n,"message_key",key,"seq",n,"sender_type",body.path("sender_type"),
                                    "sender_user_id",body.get("sender_user_id"),"message_type",1,"content",body.path("content"),"customer_profile_id","p1"));
                            syncContext.put("through_message_key",key);dynamics.put("analysis_status","STALE");
                            if(body.path("sender_type").asInt()==3)aiSends.incrementAndGet();
                            data=obj("conversation_id","10","message_id","m"+n,"seq",n,"created",true,"customer_profile_id","p1");upstreamReceipts.put(key,data);
                        }
                    }else if(path.equals("/customer/1/realtime-dynamics")) {
                        ObjectNode copy=dynamics.deepCopy();if(tamperReadback.get())copy.put("recommended_script","different persisted text");data=copy;
                    }else if(path.equals("/customer/realtime-dynamics/1")) {
                        analysisPosts.incrementAndGet();
                        check(body.path("analysis").size()==10,"upstream receives all ten replacement fields");
                        if(rejectAnalysis.get()!=0)status=rejectAnalysis.get();
                        else if(!body.path("context").equals(syncContext))status=409;
                        else {
                            body.path("analysis").fields().forEachRemaining(field->dynamics.set(field.getKey(),field.getValue()));
                            dynamics.set("initial_stage",body.path("stage_assessment").path("initial_stage"));dynamics.set("current_stage",body.path("stage_assessment").path("current_stage"));
                            syncContext.put("analysis_revision",syncContext.path("analysis_revision").asInt()+1);dynamics.put("analysis_status","READY");
                            profile.set("analyzed_through_message_key",body.path("context").path("through_message_key"));
                            data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",profile.path("version_no"),"analysis_revision",syncContext.path("analysis_revision"));
                        }
                    }else if(path.contains("knowledge")) {
                        int type=exchange.getRequestURI().getRawQuery().contains("type=1")?1:2;
                        data=obj("items",new JsonNode[]{obj("knowledge_id","K"+type,"type",type,"title","素材标记","content","素材标记：商品的正式资料","enabled",true)},"total",1);
                    }
                    else throw new AssertionError("unexpected isolated upstream "+method+" "+path);
                }
                byte[] response=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(status,response.length);exchange.getResponseBody().write(response);
            }catch(Throwable error) {fixtureError.compareAndSet(null,error);exchange.sendResponseHeaders(500,-1);}
            finally {exchange.close();}
        }
        @Override public void close() {replyRelease.countDown();releaseSend.countDown();releaseAnalysis.countDown();app.shutdown();upstream.stop(0);serverPool.shutdownNow();}
    }
}
