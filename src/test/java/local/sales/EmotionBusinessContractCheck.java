package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicBoolean;

/** Real HTTP/CAS/readback behavior against an isolated business fixture. */
public final class EmotionBusinessContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object... pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    static void check(boolean value,String label){if(!value)throw new AssertionError(label);}
    public static void main(String[] args)throws Exception {
        var temp=Files.createTempDirectory("emotion-business-check-");
        AtomicInteger patches=new AtomicInteger(),latest=new AtomicInteger(1);AtomicBoolean conflict=new AtomicBoolean();
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,
                "emotion_summary",obj("text",null,"evidence",null,"updated_at",null));
        HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        stub.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath();JsonNode data;int status=200;
            if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
            else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","c1","current_profile_id","p1","diseases",new String[0]);
            else if(path.equals("/conversation/c1"))data=obj("conversation_id","c1","customer_id","1","reception_mode","HUMAN","control_version",1,"last_message_seq",latest.get());
            else if(path.equals("/conversation/messages/c1"))data=obj("items",new JsonNode[]{obj("conversation_id","c1","message_id","m"+latest.get(),"message_key","key"+latest.get(),"seq",latest.get(),"sender_type",1,"message_type",1,"content",obj("text","怎么还没好"))},"has_more",false);
            else if(path.equals("/customer-profile/p1")) {
                if(ex.getRequestMethod().equals("PATCH")) {
                    JsonNode body=JSON.readTree(ex.getRequestBody());
                    check(body.size()==2&&body.has("expected_version")&&body.has("emotion_summary"),"patch only authorized emotion field");
                    if(conflict.get()||body.path("expected_version").asInt()!=profile.path("version_no").asInt())status=409;
                    else {patches.incrementAndGet();ObjectNode summary=body.path("emotion_summary").deepCopy();summary.put("updated_at","2026-10-14T00:00:00Z");profile.set("emotion_summary",summary);profile.put("version_no",profile.path("version_no").asInt()+1);}
                }
                data=profile.deepCopy();
            } else {status=404;data=obj();}
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable error){error.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}});
        stub.start();
        try {
            Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort()).toString());
            BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            ObjectNode summary=obj("text","焦虑","evidence","怎么还没好");
            JsonNode saved=gateway.saveEmotionSummary("1","c1","r1",1,"p1",summary);
            check(saved.path("persistence_status").asText().equals("saved")&&saved.path("summary").path("text").asText().equals("焦虑"),"CAS+readback confirms actual saved summary");
            check(gateway.businessPanel("1").path("emotion_classification").path("summary").path("text").asText().equals("焦虑"),"API query projects saved business summary");
            gateway.saveEmotionSummary("1","c1","r1",1,"p1",summary);check(patches.get()==1,"duplicate request no second PATCH");
            BusinessGateway restarted=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            check(restarted.businessPanel("1").path("emotion_classification").path("request_id").asText().equals("r1"),"restart restores receipt binding and API read");
            ((ObjectNode)profile.path("emotion_summary")).put("text","愤怒");
            check(gateway.businessPanel("1").path("emotion_classification").isNull(),"different API value hides cached label");
            conflict.set(true);
            try{gateway.saveEmotionSummary("1","c1","r2",1,"p1",summary);throw new AssertionError("CAS rejection must surface");}catch(BusinessGateway.GatewayException expected){check(expected.status==409,"conflict status");}
            check(gateway.businessPanel("1").path("emotion_classification").isNull(),"pending unconfirmed save not displayed");
            conflict.set(false);latest.set(2);
            try{gateway.saveEmotionSummary("1","c1","r1",1,"p1",summary);throw new AssertionError("stale message overwrite");}catch(BusinessGateway.GatewayException expected){check(expected.status==409,"stale status");}
            check(patches.get()==1,"stale and conflict do not update business summary");
            ObjectNode defaultCalm=obj("text","平静","evidence",null);
            JsonNode calmSaved=gateway.saveEmotionSummary("1","c1","r3",2,"p1",defaultCalm);
            check(calmSaved.path("summary").path("text").asText().equals("平静")
                    &&calmSaved.path("summary").path("evidence").isNull(),"default calm preserves null evidence through CAS and readback");
            check(gateway.businessPanel("1").path("emotion_classification").path("summary").path("text").asText().equals("平静"),"saved default calm is projected as calm");
            gateway.saveEmotionSummary("1","c1","r3",2,"p1",defaultCalm);
            check(patches.get()==2,"default calm duplicate request does not PATCH twice");
            System.out.println("情绪业务回传检查通过：SummaryPatch形状、版本CAS、独立回读、API显示、幂等、重启、冲突及旧消息保护。");
        } finally {stub.stop(0);}
    }
}
