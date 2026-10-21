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

/** Isolated HTTP upstream with bounded overlap barriers; no production auth or model calls. */
public final class ParallelSalesHarnessContractCheck {
    static void overlap(CountDownLatch batch) throws Exception {
        batch.countDown();
        if (!batch.await(5, TimeUnit.SECONDS)) throw new AssertionError("analysis batch did not overlap");
    }
    public static void main(String[] args) throws Exception {
        Path temp=Files.createTempDirectory("parallel-sales-harness-");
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
        AtomicReference<String> upstreamMode=new AtomicReference<>("AUTO");
        AtomicInteger upstreamVersion=new AtomicInteger(1);
        AtomicBoolean rejectSales=new AtomicBoolean();
        AtomicBoolean cancelInReply=new AtomicBoolean();
        AtomicReference<HarnessServer> runningApp=new AtomicReference<>();
        AtomicReference<JsonNode> savedPayload=new AtomicReference<>();
        AtomicReference<Throwable> serverFailure=new AtomicReference<>();
        Map<String,JsonNode> receipts=new java.util.concurrent.ConcurrentHashMap<>();
        CountDownLatch batchOne=new CountDownLatch(2),batchTwo=new CountDownLatch(3);
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
            JsonNode body=method.equals("GET")?obj():JSON.readTree(ex.getRequestBody());
            JsonNode data=obj();int status=200;
            synchronized(profile) {
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
                else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
                else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",upstreamMode.get(),"control_version",upstreamVersion.get(),"last_message_seq",seq.get());
                else if(path.equals("/conversation/reception/10")) {
                    if(body.path("expected_control_version").asInt()!=upstreamVersion.get())status=409;
                    else {
                        boolean changed=!upstreamMode.get().equals(body.path("reception_mode").asText());
                        upstreamMode.set(body.path("reception_mode").asText());if(changed)upstreamVersion.incrementAndGet();
                        ctx.put("control_version",upstreamVersion.get());
                        data=obj("reception_mode",upstreamMode.get(),"control_version",upstreamVersion.get(),"changed",changed);
                    }
                }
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
                            check(body.path("content").path("text").asText().equals("本轮测试回复"),"actual reply preserves generated body");
                            check(posts.get()>0,"full analysis persistence was attempted before sending");sends.incrementAndGet();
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
                    check(analysis.path("current_round_score").asInt()==61,"current score instead of prior 99");
                    check(analysis.path("emotion_score").isNull()&&analysis.path("predicted_repurchase_rate").isNull()&&analysis.path("calibration_metadata").isNull(),"unknown fields explicit null");
                    check(body.path("stage_assessment").path("initial_stage").asText().equals("LV1")&&body.path("stage_assessment").path("current_stage").asText().equals("LV4"),"current deterministic stages");
                    if(rejectSales.get()){status=422;data=obj();}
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
        HarnessServer.ReplyRunner emotion=(a,b,c,p)->{try {emotionCalls.incrementAndGet();overlap(batchOne);String text=JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message").asText();return obj("emotion_summary",obj("text","平静","evidence",text),"confidence",.9,"response_guidance","简短回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        HarnessServer.ReplyRunner purchase=(a,b,c,p)->{try {purchaseCalls.incrementAndGet();overlap(batchTwo);return obj("purchase_intent_score",20,"category","consultation","evidence",JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"),"response_guidance","回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        ConcernAnalysisAgent.Runner concern=input->{concernCalls.incrementAndGet();overlap(batchTwo);check(input.path("binding").path("profile_version").asInt()==patches.get()+1,"concern frozen after emotion");return obj("intent",obj("text","询价","evidence",input.path("current_message").path("text")),"concerns",new JsonNode[0],"ai_action_suggestion",obj("text","直接报价","material_keys",new String[0])).toString();};
        RoundScoreAgent.Runner score=input->{scoreCalls.incrementAndGet();overlap(batchTwo);check(input.path("binding").path("profile_version").asInt()==patches.get()+1,"score same frozen version");
            if(scoreCalls.get()>1)return obj("behaviors",new JsonNode[0],"upgrade_signals",new JsonNode[0],"downgrade_signals",new JsonNode[0]).toString();
            JsonNode evidence=JSON.createArrayNode().add(obj("message_key",input.path("current_message").path("message_key"),"quote","多少钱"));
            return obj("behaviors",new JsonNode[]{obj("name","主动问价","fact","询问当前商品价格","fact_key","当前目标商品的本次购买决定","relationship", "新事实","related_fact_ref",null,"evidence",evidence)},"upgrade_signals",new JsonNode[]{obj("level","LV4","name","主动问价","evidence",evidence)},"downgrade_signals",new JsonNode[0]).toString();};
        HarnessServer.ReplyRunner reply=(a,b,c,p)->{replyCalls.incrementAndGet();check(batchTwo.getCount()==0,"reply waits for analyses");check(p.contains("直接报价"),"reply sees concern action");
            if(cancelInReply.get())try {
                call(runningApp.get(),"PATCH","reception",obj("reception_mode","HUMAN","reason","fixture manual takeover","expected_control_version",call(runningApp.get(),"GET","messages",null).path("control_version")));
            }catch(Exception e){throw new RuntimeException(e);}
            return "本轮测试回复";};
        HarnessServer app=new HarnessServer(gateway,store,reply,emotion,purchase,concern,basic,score);
        runningApp.set(app);
        try {
            ObjectNode first=send("first","多少钱");JsonNode receipt=call(app,"POST","customer-messages",first);JsonNode job=done(store,"first");
            check(serverFailure.get()==null,"upstream fixture: "+serverFailure.get());
            check(job.path("phase").asText().equals("visible"),"successful full round: "+job);
            check(posts.get()==1&&sends.get()==1&&replyCalls.get()==1,"one full POST and one actual reply");
            JsonNode panel=gateway.businessPanel("1");check(panel.path("dynamics").path("recommended_script").asText().equals("本轮测试回复")&&panel.path("dynamics").path("customer_states").isEmpty(),"panel reads saved current round");
            check(panel.path("dynamics").path("analysis_status").asText().equals("STALE")
                    &&panel.path("customer_analysis_binding").path("status").asText().equals("current"),"AI waterline advances but verified customer analysis remains current without rewriting raw STALE");
            JsonNode progress=call(app,"GET","analysis/status",null);
            check(progress.path("analyzed_through_seq").asInt()==1
                    &&progress.path("through_message_key").equals(job.path("analysis_binding").path("through_message_key"))
                    &&progress.path("customer_analysis_binding").path("request_id").asText().equals("first"),"analysis progress formally bound to original customer sequence/key");
            check(posts.get()==1,"status/panel projection performs no additional sales POST");
            check(call(app,"POST","customer-messages",first).equals(receipt)&&posts.get()==1&&basicCalls.get()==1&&emotionCalls.get()==1&&purchaseCalls.get()==1&&concernCalls.get()==1&&scoreCalls.get()==1&&replyCalls.get()==1,"duplicate reruns nothing");
            rejectSales.set(true);call(app,"POST","customer-messages",send("failed","多少钱"));job=done(store,"failed");
            check(serverFailure.get()==null,"upstream failure scenario: "+serverFailure.get());
            check(job.path("phase").asText().equals("visible")&&sends.get()==2&&posts.get()==2&&replyCalls.get()==2
                    &&job.path("analysis_persistence_status").asText().equals("failed"),"failed persistence remains failed while generated body sends once: "+job);
            call(app,"POST","customer-messages",send("failed","多少钱"));check(posts.get()==2&&replyCalls.get()==2&&scoreCalls.get()==2
                    &&basicCalls.get()==2&&emotionCalls.get()==2&&purchaseCalls.get()==2&&concernCalls.get()==2,"failed duplicate not replayed");
            rejectSales.set(false);

            cancelInReply.set(true);int postsBefore=posts.get(),sendsBefore=sends.get();
            call(app,"POST","customer-messages",send("cancelled","多少钱"));job=settled(store,"cancelled");
            check(posts.get()<=postsBefore+1&&sends.get()==sendsBefore&&job.path("phase").asText().equals("suggested")
                    &&job.path("reply_text").asText().equals("本轮测试回复"),"HUMAN switch preserves recommendation without automatic delivery: "+job);
            check(customer(store).path("panel_suggested_through_seq").asLong()>=job.path("through_seq").asLong()
                    &&customer(store).path("customer_answered_through_seq").asLong()<job.path("through_seq").asLong(),"suggestions and customer-visible coverage remain separate");
            postsBefore=posts.get();
            cancelInReply.set(false);
            call(app,"PATCH","reception",obj("reception_mode","AUTO","reason","fixture restore AI","expected_control_version",call(app,"GET","messages",null).path("control_version")));
            check(customer(store).path("control_version").equals(customer(store).path("business_control_version"))
                    &&customer(store).path("control_version").asInt()==upstreamVersion.get(),"local and business controls match upstream");
            call(app,"POST","customer-messages",send("distinct-control","多少钱"));job=done(store,"distinct-control");
            check(serverFailure.get()==null,"control/recovery fixture: "+serverFailure.get());
            check(job.path("phase").asText().equals("visible")&&posts.get()==postsBefore+1&&sends.get()==sendsBefore+1,"AUTO with unified upstream controls saves and sends: "+job);
            check(gateway.businessPanel("1").path("customer_analysis_binding").path("status").asText().equals("current"),"latest customer round remains projected current after AI reply");
            int finalPosts=posts.get();
            gateway.businessSend("1",obj("conversation_id","10","client_message_id","unanalysed-new-message","text","更新的客户消息",
                    "expected_control_version",1,"expected_last_message_seq",seq.get()),1);
            panel=gateway.businessPanel("1");
            check(!panel.path("customer_analysis_binding").path("status").asText().equals("current")
                    &&panel.path("dynamics").path("analysis_status").asText().equals("STALE")&&posts.get()==finalPosts,"new unanalysed customer message revokes current projection without sales write");
            System.out.println("ParallelSalesHarnessContractCheck passed: batch overlap, complete replacement/readback, reply after failed persistence, duplicate idempotency, HUMAN suggestion coverage and AUTO delivery.");
        }finally{app.shutdown();server.stop(0);}
    }
    private static JsonNode settled(Path store,String id)throws Exception {
        long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(15);
        while(System.nanoTime()<end) {
            JsonNode task=customer(store).path("jobs").path(id);
            if(java.util.Set.of("suggested","visible","failed","superseded","review","cancelled").contains(task.path("phase").asText()))return task;
            Thread.sleep(30);
        }
        throw new AssertionError("unfinished "+id+": "+customer(store).path("jobs").path(id));
    }
}
