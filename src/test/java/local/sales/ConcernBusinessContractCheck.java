package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** Real HTTP save/readback + original Harness request, using a fully isolated business server. */
public final class ConcernBusinessContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object...pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
    static JsonNode call(HarnessServer app,String method,String op,JsonNode body)throws Exception{return app.dispatch(method,"/api/business/customers/1/"+op,Map.of(),body==null?obj():body);}
    static void await(HarnessServer app)throws Exception{long end=System.nanoTime()+java.util.concurrent.TimeUnit.SECONDS.toNanos(12);while(System.nanoTime()<end){if(call(app,"GET","analysis/status",null).path("reply").path("phase").asText().equals("suggested"))return;Thread.sleep(40);}throw new AssertionError("HUMAN sales suggestion not available");}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("concern-business-check-");
        ObjectNode product=obj("product_id","P","name","测试商品","specification","1瓶");
        ObjectNode target=obj("repurchase_target_id","T","products",new JsonNode[]{product},"core_product_id","P","cycle_product_id","P","version_no",1);
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,"target_snapshot",target,"repurchase_target_id","T","orders",new JsonNode[0]);
        ObjectNode ctx=obj("profile_id","p1","profile_version",1,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key",null);
        ObjectNode dynamics=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED","repurchase_target",target,
                "initial_stage","LV1","current_stage","LV2","next_stage","LV3","current_round_score",35,"customer_states",new JsonNode[]{obj("state","既有状态","evidence","原始依据")},
                "concern",null,"intent","旧意图","ai_action_suggestion","旧建议","recommended_script","原话术","emotion_score",66,"purchase_intent_score",47,"predicted_repurchase_rate",null);
        dynamics.set("sync_context",ctx);
        ArrayNode messages=JSON.createArrayNode();AtomicInteger seq=new AtomicInteger(),writes=new AtomicInteger(),replies=new AtomicInteger();AtomicBoolean conflict=new AtomicBoolean(),mismatch=new AtomicBoolean();
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath();int status=200;JsonNode data=obj();JsonNode body=ex.getRequestMethod().equals("GET")?obj():JSON.readTree(ex.getRequestBody());
            if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
            else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
            else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
            else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","HUMAN","control_version",1,"last_message_seq",seq.get());
            else if(path.equals("/customer-profile/p1")) {
                if(ex.getRequestMethod().equals("PATCH")){profile.set("emotion_summary",body.path("emotion_summary"));profile.put("version_no",profile.path("version_no").asInt()+1);ctx.set("profile_version",profile.get("version_no"));dynamics.put("analysis_status","STALE");}
                data=profile.deepCopy();
            }
            else if(path.equals("/conversation/messages/10")){ArrayNode reverse=JSON.createArrayNode();for(int i=messages.size()-1;i>=0;i--)reverse.add(messages.get(i));data=obj("items",reverse,"has_more",false);}
            else if(path.equals("/conversation/message/sync")) {
                int n=seq.incrementAndGet();String key=body.path("message_key").asText();
                messages.add(obj("conversation_id","10","message_id","m"+n,"message_key",key,"seq",n,"sender_type",body.path("sender_type"),"message_type",1,"content",body.path("content"),"customer_profile_id","p1"));
                ctx.put("through_message_key",key);
                data=obj("conversation_id","10","message_id","m"+n,"seq",n,"created",true,"customer_profile_id","p1");
            }
            else if(path.equals("/customer/1/realtime-dynamics")){data=dynamics.deepCopy();if(mismatch.get())((ObjectNode)data).put("intent","被篡改");}
            else if(path.equals("/customer/realtime-dynamics/1")) {
                if(conflict.get()||!body.path("context").equals(ctx)){status=409;data=obj();}
                else {
                    writes.incrementAndGet();check(body.path("producer").path("type").asText().equals("AGENT"),"producer");
                    check(body.path("analysis").path("purchase_intent_score").asInt()==47&&body.path("analysis").path("recommended_script").asText().equals("原话术"),"other saved data preserved");
                    for(var it=body.path("analysis").fields();it.hasNext();){var field=it.next();if(!field.getKey().equals("calibration_metadata"))dynamics.set(field.getKey(),field.getValue());}
                    ctx.put("analysis_revision",ctx.path("analysis_revision").asInt()+1);dynamics.put("analysis_status","READY");
                    data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",profile.path("version_no"),"analysis_revision",ctx.path("analysis_revision"),"analyzed_at","fixture-now");
                }
            } else if(path.contains("knowledge"))data=obj("items",new JsonNode[0],"total",0);
            else {status=404;}
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable error){error.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}});server.start();
        Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
        HarnessServer.ReplyRunner emotion=(a,b,c,p)->{try{String text=JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message").asText();return obj("emotion_summary",obj("text","平静","evidence",text),"confidence",0.9,"response_guidance","简短回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        HarnessServer.ReplyRunner purchase=(a,b,c,p)->{try{return obj("purchase_intent_score",20,"category","consultation","evidence",JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"),"response_guidance","回应").toString();}catch(Exception e){throw new RuntimeException(e);}};
        ConcernAnalysisAgent.Runner concern=in->{String text=in.path("current_message").path("text").asText();ObjectNode value=obj("intent",obj("text","询价","evidence",text),"ai_action_suggestion",obj("text","直接报价","material_keys",new String[0]));
            var item=value.putArray("concerns").addObject().put("type","价格").put("description","担心价格过高").put("state","active");item.putArray("evidence").addObject().put("message_key",in.path("current_message").path("message_key").asText()).put("quote",text);return value.toString();};
        HarnessServer app=new HarnessServer(gateway,temp.resolve("store.json"),(a,b,c,p)->{replies.incrementAndGet();return "测试回复";},emotion,purchase,concern);
        try {
            call(app,"POST","customer-messages",obj("client_message_id","first","conversation_id","10","text","多少钱"));await(app);
            check(writes.get()==0&&replies.get()==1,"HUMAN creates a sales suggestion without an incomplete replacement write");
            JsonNode state=HarnessStateStore.read(temp.resolve("store.json"));JsonNode job=state.path("business_customers").elements().next().path("jobs").path("first");
            check(job.path("phase").asText().equals("suggested")&&!job.has("sync_receipt")&&job.path("analysis_persistence_status").asText().equals("skipped"),"partial fixture results never fabricate a complete save or a customer reply");
            JsonNode originalSaved=gateway.saveDialogueAnalysis("1","10","first",1,"多少钱",job.path("concern_save_snapshot"),job.path("concern_analysis"));
            check(originalSaved.path("persistence_status").asText().equals("saved")&&originalSaved.path("readback").isObject()&&writes.get()==1,"independent original concern save preserves its real readback contract");
            JsonNode panel=gateway.businessPanel("1");
            check(panel.path("dynamics").path("concern").path("description").asText().equals("担心价格过高"),"panel concern description saved");
            check(panel.path("dynamics").path("intent").asText().equals("询价")&&panel.path("dynamics").path("ai_action_suggestion").asText().equals("直接报价"),"panel intent and suggestion saved");
            check(job.path("concern_analysis").path("binding").path("profile_version").asInt()==2,"snapshot after emotion own update");
            gateway.saveDialogueAnalysis("1","10","first",1,"多少钱",job.path("concern_save_snapshot"),job.path("concern_analysis"));
            check(writes.get()==1,"duplicate saved request performs readback without new POST");
            BusinessGateway restarted=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            check(restarted.businessPanel("1").path("dynamics").path("intent").asText().equals("询价"),"restart business readback");
            conflict.set(true);call(app,"POST","customer-messages",obj("client_message_id","second","conversation_id","10","text","太贵了"));await(app);
            state=HarnessStateStore.read(temp.resolve("store.json"));job=state.path("business_customers").elements().next().path("jobs").path("second");
            check(writes.get()==1&&replies.get()==2&&job.has("concern_analysis")&&job.path("phase").asText().equals("suggested"),"original result and HUMAN suggestion remain independent of auxiliary writes");
            JsonNode snapshot=job.path("concern_save_snapshot");JsonNode analysis=job.path("concern_analysis");
            try{gateway.saveDialogueAnalysis("1","10","second",2,"太贵了",snapshot,analysis);throw new AssertionError("auxiliary save conflict accepted");}catch(BusinessGateway.GatewayException expected){check(expected.status==409,"auxiliary CAS conflict is real");}
            conflict.set(false);ctx.put("analysis_revision",ctx.path("analysis_revision").asInt()+1);
            try{gateway.saveDialogueAnalysis("1","10","second",2,"太贵了",snapshot,analysis);throw new AssertionError("stale snapshot accepted");}catch(BusinessGateway.GatewayException expected){check(expected.status==409,"CAS stale rejection");}
            check(writes.get()==1,"stale data not submitted");
            mismatch.set(true);
            call(app,"POST","customer-messages",obj("client_message_id","third","conversation_id","10","text","仍然担心价格"));await(app);
            state=HarnessStateStore.read(temp.resolve("store.json"));job=state.path("business_customers").elements().next().path("jobs").path("third");
            try{gateway.saveDialogueAnalysis("1","10","third",3,"仍然担心价格",job.path("concern_save_snapshot"),job.path("concern_analysis"));throw new AssertionError("mismatched readback accepted");}catch(BusinessGateway.GatewayException expected){check(expected.status==502,"mismatched independent readback remains failed");}
            check(writes.get()==2&&replies.get()==3&&job.path("phase").asText().equals("suggested")&&job.has("concern_analysis"),"HTTP success with mismatched independent GET is not saved; generated HUMAN suggestion remains");
            ObjectNode probability=dynamics.deepCopy();probability.put("predicted_repurchase_rate",0.7);
            try{ConcernSavePayload.build(probability,job.path("concern_analysis"),"calibration",null);throw new AssertionError("probability proof erased");}catch(java.io.IOException expected){check(expected.getMessage().contains("calibration"),"missing calibration refuses replace");}
            System.out.println("顾虑保存检查通过：原任务绑定→完整保存保留其他字段→独立GET回读→三个panel字段；版本冲突保留分析且回复继续、重启回读。");
        }finally{app.shutdown();server.stop(0);}
    }
}
