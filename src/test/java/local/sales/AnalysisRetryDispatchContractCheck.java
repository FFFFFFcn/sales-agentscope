package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated HTTP contract: full current results, original bindings, CAS, receipts and readback. */
public final class AnalysisRetryDispatchContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object...p){ObjectNode n=JSON.createObjectNode();for(int i=0;i<p.length;i+=2)n.set((String)p[i],JSON.valueToTree(p[i+1]));return n;}
    static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
    static void rejected(Runnable work,String why){try{work.run();throw new AssertionError(why);}catch(BusinessGateway.GatewayException expected){}}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("full-analysis-check-");
        ObjectNode ctx=obj("profile_id","p1","profile_version",2,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key","mk1");
        ObjectNode dynamic=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED", "initial_stage",null,"current_stage",null,
                "current_round_score",9,"customer_states",new Object[]{obj("state","legacy","evidence","legacy")},
                "concern",null,"intent","legacy","ai_action_suggestion","legacy","recommended_script","legacy",
                "emotion_score",99,"purchase_intent_score",99,"predicted_repurchase_rate",0.7);
        ObjectNode product=obj("product_id","P","name","测试商品","specification","1瓶");
        ObjectNode target=obj("repurchase_target_id","T","products",new Object[]{product},"core_product_id","P","cycle_product_id","P","version_no",1);
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",2,"ended_at",null,"repurchase_target_id","T","target_snapshot",target,"orders",new Object[0]);
        dynamic.set("repurchase_target",target);dynamic.set("sync_context",ctx);
        var latest=new AtomicInteger(1);var sender=new AtomicInteger(3);
        var history=JSON.createArrayNode();history.add(obj("conversation_id","10","message_id","m1","seq",1,"sender_type",1,"message_type",1,"content",obj("text","多少钱"),"customer_profile_id","p1"));
        var failWrites=new java.util.concurrent.atomic.AtomicBoolean(true);
        var gate=new java.util.concurrent.atomic.AtomicBoolean(false);
        var writeEntered=new java.util.concurrent.CountDownLatch(1);var writeRelease=new java.util.concurrent.CountDownLatch(1);
        AtomicInteger attempts=new AtomicInteger();AtomicInteger writes=new AtomicInteger();AtomicReference<String> mismatch=new AtomicReference<>("");
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath();int status=200;JsonNode data=obj();
            if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
            else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
            else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
            else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","HUMAN","control_version",1,"last_message_seq",latest.get());
            else if(path.equals("/customer-profile/p1"))data=profile.deepCopy();
            else if(path.equals("/conversation/messages/10")){var reverse=JSON.createArrayNode();for(int i=history.size()-1;i>=0;i--)reverse.add(history.get(i));data=obj("items",reverse,"has_more",false);}
            else if(path.equals("/customer/1/realtime-dynamics")){ObjectNode copy=dynamic.deepCopy();if(!mismatch.get().isEmpty())copy.put(mismatch.get(),"tampered");data=copy;}
            else if(path.equals("/customer/realtime-dynamics/1")) {
                JsonNode body=JSON.readTree(ex.getRequestBody());attempts.incrementAndGet();
                if(gate.get()){writeEntered.countDown();writeRelease.await();}
                if(failWrites.get()){status=503;}else if(!body.path("context").equals(ctx)){status=409;}else {
                    check(body.path("analysis").size()==10,"exact full fields");writes.incrementAndGet();
                    body.path("analysis").fields().forEachRemaining(e->{if(!e.getKey().equals("calibration_metadata"))dynamic.set(e.getKey(),e.getValue());});
                    for(String stage:new String[]{"initial_stage","current_stage"})dynamic.set(stage,body.path("stage_assessment").path(stage));
                    ctx.put("analysis_revision",1);dynamic.put("analysis_status","READY");
                    // Upstream may normalize decimal scores to integers.
                    dynamic.put("current_round_score",61);
                    data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",2,"analysis_revision",1);
                }
            }else status=404;
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable failure){failure.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}});server.start();
        try {
            String base="http://127.0.0.1:"+server.getAddress().getPort();
            Files.writeString(temp.resolve("auth.json"),obj("base_url",base).toString());
            ObjectNode store=obj();store.set(base+"|5|web-1-2|1|r1",obj("conversation_id","10","receipt",obj("seq",1),"body",obj("text","多少钱"),"payload",obj("message_key","mk1","customer_id","1","enterprise_id","5","sender_type",1,"message_type",1,"customer_profile_id","p1","content",obj("text","多少钱")),"upstream_receipt",obj("conversation_id","10","message_id","m1","seq",1)));
            Files.writeString(temp.resolve("receipts.json"),store.toString());
            BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            JsonNode snapshot=dynamic.deepCopy();
            ObjectNode binding=obj("customer_id","1","profile_id","p1","conversation_id","10","request_id","r1","profile_version",2,
                    "control_version",1,"business_control_version",1,"seq",1,"through_message_seq",1,"message_key","mk1","through_message_key","mk1","analysis_revision",0);
            ObjectNode purchase=obj("request_id","r1","purchase_intent_score",20,"binding",binding);
            ObjectNode concern=obj("binding",binding,"concerns",new Object[0],"intent",obj("text","询价"),"ai_action_suggestion",obj("text","直接报价"));
            ((ObjectNode)concern.path("binding")).put("profile_version",2L);
            ObjectNode score=obj("original_request_id","r1","binding",binding,"current_round_score",new java.math.BigDecimal("61.0"),"initial_stage","LV1","current_stage","LV4");
            ObjectNode projectedTarget=target.deepCopy();projectedTarget.put("source","profile_snapshot");
            ((ObjectNode)score.path("binding")).put("target_id","T").put("target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(projectedTarget)));
            concern.set("execution_binding",score.path("binding").deepCopy());
            binding.put("account_id","2").put("enterprise_id","5");
            String scope=RoundScoreAgent.hash(Integer.toHexString(base.hashCode())+"|5|2|1|10");
            ObjectNode task=obj("request_id","r1","phase","review","analysis_persistence_status","failed","analysis_error","first-original-failure",
                    "control_version",1,"business_control_version",1,"through_seq",1,"text","多少钱","reply_text","本轮回复",
                    "analysis_payload",FullSalesAnalysisPayload.build(snapshot,purchase,concern,score,"本轮回复","r1"),
                    "analysis_snapshot",snapshot,"analysis_binding",binding,"purchase_intent_analysis",purchase,"purchase_intent_binding",binding,
                    "concern_analysis",concern,"round_score_result",score);
            ObjectNode customer=obj("customer_id","1","conversation_id","10","customer_profile_id","p1","scope",scope,
                    "account_id","2","enterprise_id","5","harness_owned",true,"reception_mode","human","control_version",1,
                    "business_reception_mode","human","business_control_version",1,"last_message_seq",1,"last_job","r1","jobs",obj("r1",task));
            ObjectNode harnessState=obj("customers",obj("fixture",obj("customer_id","fixture","jobs",obj())),"creates",obj(),"business_customers",obj(scope,customer));
            Path statePath=temp.resolve("harness.json");Files.writeString(statePath,harnessState.toString());
            HarnessServer harness=new HarnessServer(gateway,statePath,(a,b,c,d)->{throw new AssertionError("retry must not infer");});
            String retry="/api/business/customers/1/analysis-preview/retry";
            try {
                try{harness.dispatch("POST",retry,java.util.Map.of(),obj("request_id","r1"));throw new AssertionError("failure accepted");}
                catch(BusinessGateway.GatewayException expected){check(expected.status==503,"original upstream status retained");}
                JsonNode failed=HarnessStateStore.read(statePath).path("business_customers").path(scope).path("jobs").path("r1");
                check(failed.path("analysis_persistence_status").asText().equals("failed"),"dispatch failure persisted");
                check(failed.path("analysis_error").asText().equals("first-original-failure"),"first failure retained");
                check(failed.has("analysis_retry_error")&&failed.path("analysis_retry_attempts").asInt()==1,"retry error and count retained");
                failWrites.set(false);gate.set(true);
                var executor=java.util.concurrent.Executors.newSingleThreadExecutor();
                var future=executor.submit(()->harness.dispatch("POST",retry,java.util.Map.of(),obj("request_id","r1")));
                check(writeEntered.await(10,java.util.concurrent.TimeUnit.SECONDS),"retry reached original POST");
                JsonNode pending=harness.dispatch("GET","/api/business/customers/1/analysis-preview",java.util.Map.of("conversation_id","10"),obj());
                check(pending.path("preview").path("persistence_status").asText().equals("pending"),"pending observable during upstream save");
                check(pending.path("preview").path("error").asText().equals("first-original-failure"),"pending keeps first failure");
                writeRelease.countDown();JsonNode saved=future.get(10,java.util.concurrent.TimeUnit.SECONDS);executor.shutdown();gate.set(false);
                check(saved.path("persistence_status").asText().equals("saved")&&saved.path("receipt").path("persistence_status").asText().equals("saved"),"actual receipt returned");
                check(writes.get()==1&&attempts.get()==2,"one failed and one successful original write");
                JsonNode independent=gateway.businessPanel("1").path("dynamics");
                check(independent.path("purchase_intent_score").asInt()==20&&independent.path("current_round_score").asInt()==61,"independent business readback");
                JsonNode persisted=HarnessStateStore.read(statePath).path("business_customers").path(scope).path("jobs").path("r1");
                check(persisted.path("analysis_error").asText().equals("first-original-failure")&&persisted.path("analysis_retry_attempts").asInt()==2,"success preserves original failure and attempt count");
                // New original request deliberately retains stale CAS snapshot; local binding remains current.
                ObjectNode staleTask=task.deepCopy();staleTask.put("request_id","r2");
                for(String name:new String[]{"analysis_binding","purchase_intent_binding"})((ObjectNode)staleTask.path(name)).put("request_id","r2");
                ((ObjectNode)staleTask.path("purchase_intent_analysis")).put("request_id","r2");
                ((ObjectNode)staleTask.path("purchase_intent_analysis").path("binding")).put("request_id","r2");
                ((ObjectNode)staleTask.path("concern_analysis").path("binding")).put("request_id","r2");
                ((ObjectNode)staleTask.path("concern_analysis").path("execution_binding")).put("request_id","r2");
                ((ObjectNode)staleTask.path("round_score_result")).put("original_request_id","r2");
                ((ObjectNode)staleTask.path("round_score_result").path("binding")).put("request_id","r2");
                var stateField=HarnessServer.class.getDeclaredField("state");stateField.setAccessible(true);
                ObjectNode active=(ObjectNode)((ObjectNode)stateField.get(harness)).path("business_customers").path(scope);
                active.put("last_job","r2");((ObjectNode)active.path("jobs")).set("r2",staleTask);
                ObjectNode receipts=(ObjectNode)JSON.readTree(Files.readString(temp.resolve("receipts.json")));
                receipts.set(base+"|5|web-1-2|1|r2",receipts.path(base+"|5|web-1-2|1|r1").deepCopy());Files.writeString(temp.resolve("receipts.json"),receipts.toString());
                try{harness.dispatch("POST",retry,java.util.Map.of(),obj("request_id","r2"));throw new AssertionError("stale CAS accepted");}
                catch(BusinessGateway.GatewayException expected){check(expected.status==409,"stale CAS rejected");}
                check(writes.get()==1,"stale CAS never overwrites saved result");
                try{harness.dispatch("POST",retry,java.util.Map.of(),obj("request_id","r1"));throw new AssertionError("old request accepted");}
                catch(RuntimeException expected){check(expected.getMessage().contains("最新"),"outdated request rejected");}
                Path evidence=Path.of("outputs/panel-fast-path-20261016");Files.createDirectories(evidence);
                Files.writeString(evidence.resolve("retry-dispatch-evidence.json"),obj("fixture",true,"failed",failed,"pending",pending,"saved",saved,
                        "independent_readback",independent,"successful_writes",writes.get(),"write_attempts",attempts.get(),"stale_cas_rejected",true,"outdated_request_rejected",true).toPrettyString());
                System.out.println("AnalysisRetryDispatchContractCheck passed: failed -> pending -> saved receipt -> independent GET; first failure retained; stale CAS and old request rejected; no model inference.");
            } finally {writeRelease.countDown();harness.shutdown();}
        }finally{server.stop(0);}
    }
}
