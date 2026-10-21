package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** New-message interruption with an isolated upstream and deterministic blocked generation; no live model. */
public final class ReplyInterruptionContractCheck {
    static void overlap(CountDownLatch batch) throws Exception {
        batch.countDown();
        if (!batch.await(5, TimeUnit.SECONDS)) throw new AssertionError("analysis batch did not overlap");
    }
    public static void main(String[] args) throws Exception {
        Path temp=Files.createTempDirectory("reply-interruption-");
        Path store=temp.resolve("store.json");
        ObjectNode target=obj("repurchase_target_id","T","version_no",1,"core_product_id","P","cycle_product_id","P",
                "products",new JsonNode[]{obj("product_id","P","name","测试商品","specification","1瓶")});
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,
                "repurchase_target_id","T","target_snapshot",target,"orders",new JsonNode[0]);
        ObjectNode ctx=obj("profile_id","p1","profile_version",1,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key",null);
        ObjectNode dynamics=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED","repurchase_target",target,
                "initial_stage","LV1","current_stage","LV1","current_round_score",99,"customer_states",new String[]{"旧标签"},
                "concern",null,"intent","旧意图","ai_action_suggestion","旧建议","recommended_script","旧话术","emotion_score",66,
                "purchase_intent_score",99,"predicted_repurchase_rate",null);
        dynamics.set("sync_context",ctx);
        ArrayNode messages=JSON.createArrayNode();
        AtomicInteger seq=new AtomicInteger(), patches=new AtomicInteger(), posts=new AtomicInteger(), sends=new AtomicInteger(),
                basicCalls=new AtomicInteger(), emotionCalls=new AtomicInteger(), purchaseCalls=new AtomicInteger(), concernCalls=new AtomicInteger(), scoreCalls=new AtomicInteger(), replyCalls=new AtomicInteger();
        AtomicBoolean rejectSales=new AtomicBoolean(), rejectReply=new AtomicBoolean();
        AtomicInteger pythonReplies=new AtomicInteger(), prepares=new AtomicInteger(), delivered=new AtomicInteger();
        AtomicReference<JsonNode> savedPayload=new AtomicReference<>();
        AtomicReference<Throwable> serverFailure=new AtomicReference<>();
        Map<String,JsonNode> receipts=new java.util.concurrent.ConcurrentHashMap<>();
        CountDownLatch batchOne=new CountDownLatch(2),batchTwo=new CountDownLatch(3);
        CountDownLatch secondSyncEntered=new CountDownLatch(1), releaseSecondSync=new CountDownLatch(1);
        var upstreamWorkers=java.util.concurrent.Executors.newCachedThreadPool();
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.setExecutor(upstreamWorkers);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
            JsonNode body=method.equals("GET")?obj():JSON.readTree(ex.getRequestBody());
            JsonNode data=obj();int status=200;
            if(path.equals("/conversation/message/sync")&&body.path("sender_type").asInt()==1
                    &&body.path("content").path("text").asText().equals("已经三个月了")) {
                secondSyncEntered.countDown();
                check(releaseSecondSync.await(8,TimeUnit.SECONDS),"release delayed second customer upstream receipt");
            }
            synchronized(profile) {
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
                else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
                else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","AUTO","control_version",1,"last_message_seq",seq.get());
                else if(path.equals("/customer-profile/p1")) {
                    if(method.equals("PATCH")) {
                        check(body.path("expected_version").equals(profile.path("version_no")),"emotion CAS");
                        profile.set("emotion_summary",body.path("emotion_summary"));profile.put("version_no",profile.path("version_no").asInt()+1);
                        ctx.set("profile_version",profile.path("version_no"));patches.incrementAndGet();dynamics.put("analysis_status","STALE");
                    }
                    data=profile.deepCopy();
                } else if(path.equals("/conversation/messages/10")) {
                    ArrayNode reverse=JSON.createArrayNode();for(int i=messages.size()-1;i>=0;i--)reverse.add(messages.get(i));
                    data=obj("items",reverse,"has_more",false);
                } else if(path.equals("/conversation/message/sync")) {
                    String key=body.path("message_key").asText();data=receipts.get(key);
                    if(data==null) {
                        if(body.path("sender_type").asInt()==3) {
                            if(rejectReply.get()){ byte[] failed=obj("code",503,"data",obj()).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8); ex.sendResponseHeaders(503,failed.length); ex.getResponseBody().write(failed);return;}
                            check(!rejectSales.get(),"failed sales save must not send reply");
                            check(savedPayload.get()!=null&&dynamics.path("analysis_status").asText().equals("READY"),"reply after verified sales save");sends.incrementAndGet();
                            check(body.path("content").path("text").asText().equals(savedPayload.get().path("analysis").path("recommended_script").asText()),"actual reply matches saved script");
                        }
                        int n=seq.incrementAndGet();
                        messages.add(obj("conversation_id","10","message_id","m"+n,"message_key",key,"seq",n,"sender_type",body.path("sender_type"),"message_type",1,"content",body.path("content"),"customer_profile_id","p1"));
                        ctx.put("through_message_key",key);dynamics.put("analysis_status","STALE");
                        data=obj("conversation_id","10","message_id","m"+n,"seq",n,"created",true,"customer_profile_id","p1");receipts.put(key,data);
                    }
                } else if(path.equals("/customer/1/realtime-dynamics"))data=dynamics.deepCopy();
                else if(path.equals("/customer/realtime-dynamics/1")) {
                    posts.incrementAndGet();
                    check(body.path("context").equals(ctx),"one common current snapshot");
                    JsonNode analysis=body.path("analysis");
                    check(analysis.size()==10&&analysis.path("customer_states").isArray()&&analysis.path("customer_states").isEmpty(),"all ten fields; deferred states empty");
                    check(analysis.path("purchase_intent_score").asInt()==20&&analysis.path("recommended_script").asText().equals("本轮测试回复"),"current purchase and reply");
                    check(analysis.path("current_round_score").asInt()==0,"unscored replacement preserves deterministic baseline");
                    check(analysis.path("emotion_score").isNull()&&analysis.path("predicted_repurchase_rate").isNull()&&analysis.path("calibration_metadata").isNull(),"unknown fields explicit null");
                    check(body.path("stage_assessment").path("initial_stage").asText().equals("LV1")&&body.path("stage_assessment").path("current_stage").asText().equals("LV1"),"current deterministic stages");
                    if(rejectSales.get()){status=503;data=obj();}
                    else {
                        savedPayload.set(body.deepCopy());analysis.fields().forEachRemaining(field->dynamics.set(field.getKey(),field.getValue()));
                        dynamics.set("initial_stage",body.path("stage_assessment").path("initial_stage"));dynamics.set("current_stage",body.path("stage_assessment").path("current_stage"));
                        ctx.put("analysis_revision",ctx.path("analysis_revision").asInt()+1);dynamics.put("analysis_revision",ctx.path("analysis_revision").asInt());dynamics.put("analysis_status","READY");
                        profile.set("analyzed_through_message_key",body.path("context").path("through_message_key"));
                        data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",profile.path("version_no"),"analysis_revision",ctx.path("analysis_revision"),"analyzed_at","fixture-now");
                    }
                } else if(path.contains("knowledge"))data=obj("items",new JsonNode[0],"total",0);
                else throw new AssertionError("unexpected upstream "+method+" "+path);
            }
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable failure){serverFailure.compareAndSet(null,failure);ex.sendResponseHeaders(500,-1);}finally{ex.close();}});
        server.start();
        Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
        HarnessServer.ReplyRunner basic=(a,b,c,p)->{try {basicCalls.incrementAndGet();overlap(batchOne);return obj("address",null,"gender",null,"phone",null,"diseases",new JsonNode[0]).toString();}catch(Exception e){throw new RuntimeException(e);}};
        HarnessServer.ReplyRunner emotion=(a,b,c,p)->{try {emotionCalls.incrementAndGet();overlap(batchOne);String text=JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message").asText();return obj("emotion_summary",obj("text","平静","evidence",null),"confidence",0,"response_guidance","简短回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        HarnessServer.ReplyRunner purchase=(a,b,c,p)->{try {purchaseCalls.incrementAndGet();overlap(batchTwo);return obj("purchase_intent_score",20,"category","consultation","evidence",JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"),"response_guidance","回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        ConcernAnalysisAgent.Runner concern=input->{concernCalls.incrementAndGet();overlap(batchTwo);check(input.path("binding").path("profile_version").asInt()==patches.get()+1,"concern frozen after emotion");return obj("intent",obj("text","询价","evidence",input.path("current_message").path("text")),"concerns",new JsonNode[0],"ai_action_suggestion",obj("text","直接报价","material_keys",new String[0])).toString();};
        RoundScoreAgent.Runner score=input->{scoreCalls.incrementAndGet();overlap(batchTwo);
            return obj("behaviors",new JsonNode[0],"upgrade_signals",new JsonNode[0],"downgrade_signals",new JsonNode[0]).toString();};
        HarnessServer.ReplyRunner reply=(a,b,c,p)->{throw new AssertionError("Java reply Agent must not run");};
        CountDownLatch oldReplyEntered=new CountDownLatch(1), oldReplyInterrupted=new CountDownLatch(1);
        AtomicReference<ObjectNode> secondInput=new AtomicReference<>();
        PythonReception.Runner reception=command->{
            String action=command.path("action").asText();
            String id=command.path("binding").path("request_id").asText();
            if(action.equals("reply_prepared")) {
                pythonReplies.incrementAndGet();
                if(id.equals("first")) {
                    oldReplyEntered.countDown();
                    try {
                        new CountDownLatch(1).await(10,TimeUnit.SECONDS);
                        throw new java.io.IOException("first reply was never interrupted");
                    } catch(InterruptedException cancelled) {
                        oldReplyInterrupted.countDown();
                        Thread.currentThread().interrupt();
                        throw new java.io.IOException("isolated cancelled reply",cancelled);
                    }
                }
                secondInput.set(command.deepCopy());
            } else if(action.equals("delivered")) delivered.incrementAndGet();
            ObjectNode binding=command.path("binding").deepCopy();
            ObjectNode result=obj("engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","version","reception-v1",
                    "binding",binding,"sop_id","first_consultation","sop_version",1,"sop_run_id","fixture-first-consultation",
                    "run_state",obj("status","waiting","id","fixture-first-consultation"),"reply_result_version","plaintext-v1",
                    "projection",obj("optional_questions_used",0,"pending_question","duration"),
                    "agent_state",obj("fixture_request",id),"reply_text",action.equals("prepare")?null:"本轮测试回复",
                    "analysis",obj("fields",obj(),"optional_question",null));
            if(action.equals("prepare")) {
                prepares.incrementAndGet();
                result.put("prepared_version","reception-prepare-v1").set("prepared_binding",binding.deepCopy());
                result.put("prepared_context_hash","fixture-context-hash").put("prepared_saved_hash","fixture-saved-hash");
            }
            return result;
        };
        HarnessServer app=new HarnessServer(gateway,store,reply,emotion,purchase,concern,basic,score,reception);
        try {
            call(app,"POST","customer-messages",send("first","多少钱"));
            check(oldReplyEntered.await(5,TimeUnit.SECONDS),"first reply is running before second message");
            ObjectNode second=send("second","已经三个月了");
            var pendingSecond=java.util.concurrent.CompletableFuture.supplyAsync(()->{
                try { return call(app,"POST","customer-messages",second); }
                catch(Exception failure) { throw new java.util.concurrent.CompletionException(failure); }
            });
            check(secondSyncEntered.await(3,TimeUnit.SECONDS),"second customer sync reaches delayed upstream");
            check(oldReplyInterrupted.await(3,TimeUnit.SECONDS),"new customer message interrupts old runner before upstream acceptance");
            check(releaseSecondSync.getCount()==1&&!pendingSecond.isDone(),"old runner stops while customer sync receipt is still blocked");
            check(sends.get()==0&&posts.get()==0,"blocked customer receipt cannot send or save old reply");
            releaseSecondSync.countDown();
            JsonNode accepted=pendingSecond.get(5,TimeUnit.SECONDS);
            JsonNode old=PythonReceptionHarnessContractCheck.settled(store,"first",false);
            check(old.path("phase").asText().equals("superseded"),"old unpublished generation is superseded: "+old);
            JsonNode current=PythonReceptionHarnessContractCheck.settled(store,"second",true);
            check(current.path("phase").asText().equals("visible"),"second reply delivered: "+current);
            check(secondInput.get()!=null,"second reply executed");
            JsonNode context=secondInput.get().path("context");
            check(context.path("new_customer_message").asText().equals("已经三个月了"),"latest customer text remains new query");
            check(context.path("prior_messages").toString().contains("多少钱"),"first customer message preserved in new generation history");
            check(!old.has("sync_receipt")&&!old.has("analysis_writeback_receipt"),"cancelled request never acquires formal save/send receipts");
            check(sends.get()==1&&posts.get()==1&&delivered.get()==1,"only replacement round saves and delivers");
            check(call(app,"POST","customer-messages",second).equals(accepted),"duplicate second message returns original acceptance");
            check(pythonReplies.get()==2&&sends.get()==1,"duplicate neither regenerates nor resends");
            check(serverFailure.get()==null,"isolated upstream failure: "+serverFailure.get());
            System.out.println("ReplyInterruptionContractCheck passed: active runner interruption, superseded old request without save/send, interruption before delayed upstream receipt, combined customer history, one replacement delivery, idempotent retry.");
        } finally { releaseSecondSync.countDown();app.shutdown();server.stop(0);upstreamWorkers.shutdownNow(); }
    }
}
