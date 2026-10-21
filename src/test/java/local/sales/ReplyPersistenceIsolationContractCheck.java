package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated business API: persistence rejection does not constrain the original generated text. */
public final class ReplyPersistenceIsolationContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object...pairs) {
        ObjectNode result=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)result.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return result;
    }
    private static void check(boolean ok,String message) {if(!ok)throw new AssertionError(message);}
    private static void rejected(Runnable action,int status,String message) {
        try {action.run();throw new AssertionError(message);}
        catch(BusinessGateway.GatewayException expected) {check(expected.status==status,message+": "+expected.status);}
    }

    public static void main(String[] args)throws Exception {
        for(int length:new int[]{4097,8001,32769})checkReply(length);
        System.out.println("回复持久化隔离契约通过：4097/8001/32769正文原文直通、分析保存422不影响正文、消息幂等、HUMAN权限与真实发送失败。");
    }

    private static void checkReply(int length)throws Exception {
        String reply=" \n"+"答".repeat(length)+"？？ https://example.test/product?a=1&b=2 \n";
        Path temp=Files.createTempDirectory("reply-persistence-check-");
        AtomicInteger lastSeq=new AtomicInteger(1),messagePosts=new AtomicInteger(),analysisPosts=new AtomicInteger(),sendFailure=new AtomicInteger();
        AtomicReference<String> reception=new AtomicReference<>("AUTO");
        AtomicReference<JsonNode> submitted=new AtomicReference<>();
        ArrayNode history=JSON.createArrayNode().add(obj("conversation_id","10","message_id","m1","message_key","mk1",
                "seq",1,"sender_type",1,"message_type",1,"customer_profile_id","p1","content",obj("text","多少钱")));
        ObjectNode context=obj("profile_id","p1","profile_version",2,"analysis_revision",0,
                "conversation_id","10","control_version",1,"through_message_key","mk1");
        ObjectNode snapshot=obj("profile_id","p1","sync_context",context,"analysis_status","NOT_ANALYZED");
        HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        stub.createContext("/",exchange->{
            try {
                String path=exchange.getRequestURI().getPath();int status=200;JsonNode data=obj();
                switch(path) {
                    case "/employee/me" -> data=obj("user_id","2","enterprise_id","5");
                    case "/enterprise/current" -> data=obj("enterprise_id","5");
                    case "/customer/1" -> data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
                    case "/conversation/10" -> data=obj("conversation_id","10","customer_id","1","reception_mode",reception.get(),
                            "control_version",1,"last_message_seq",lastSeq.get());
                    case "/customer/1/realtime-dynamics" -> data=snapshot;
                    case "/customer/realtime-dynamics/1" -> {
                        JsonNode payload=JSON.readTree(exchange.getRequestBody());analysisPosts.incrementAndGet();
                        check(payload.path("analysis").size()==10,"persistence remains a complete replacement");
                        check(payload.path("analysis").path("recommended_script").asText().equals(reply),"analysis POST keeps full reply");
                        status=422;
                    }
                    case "/conversation/message/sync" -> {
                        JsonNode payload=JSON.readTree(exchange.getRequestBody());submitted.set(payload);messagePosts.incrementAndGet();
                        if(sendFailure.get()!=0)status=sendFailure.get();
                        else {
                            int seq=lastSeq.incrementAndGet();ObjectNode message=payload.deepCopy();
                            message.put("conversation_id","10").put("message_id","m"+seq).put("seq",seq);history.add(message);
                            data=obj("conversation_id","10","message_id","m"+seq,"seq",seq,"customer_profile_id","p1","created",true);
                        }
                    }
                    case "/conversation/messages/10" -> {
                        long before=Long.MAX_VALUE;int limit=50;
                        for(String part:exchange.getRequestURI().getRawQuery().split("&")) {
                            String[] pair=part.split("=",2);
                            if(pair[0].equals("limit"))limit=Integer.parseInt(pair[1]);
                            if(pair[0].equals("before_seq"))before=Long.parseLong(pair[1]);
                        }
                        ArrayNode items=JSON.createArrayNode();boolean more=false;
                        for(int i=history.size()-1;i>=0;i--)if(history.get(i).path("seq").asLong()<before) {
                            if(items.size()==limit){more=true;break;}
                            items.add(history.get(i));
                        }
                        data=obj("items",items,"has_more",more,"next_before_seq",more?items.get(items.size()-1).path("seq"):null);
                    }
                    default -> status=404;
                }
                byte[] response=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(status,response.length);exchange.getResponseBody().write(response);
            }catch(Throwable error) {
                error.printStackTrace();exchange.sendResponseHeaders(500,-1);
            }finally {exchange.close();}
        });
        stub.start();
        try {
            String base="http://127.0.0.1:"+stub.getAddress().getPort();
            Path auth=temp.resolve("auth.json"),receipts=temp.resolve("receipts.json");
            Files.writeString(auth,obj("base_url",base).toString());
            ObjectNode store=obj();
            store.set(base+"|5|web-1-2|1|r1",obj("conversation_id","10","receipt",obj("seq",1),"body",obj("text","多少钱"),
                    "payload",obj("message_key","mk1")));
            Files.writeString(receipts,store.toString());
            BusinessGateway gateway=new BusinessGateway(auth,"fixture-token",receipts);
            ObjectNode binding=obj("customer_id","1","profile_id","p1","conversation_id","10","request_id","r1",
                    "profile_version",2,"business_control_version",1,"through_message_seq",1,"seq",1,
                    "message_key","mk1","through_message_key","mk1","analysis_revision",0);
            ObjectNode purchase=obj("request_id","r1","purchase_intent_score",20,"binding",binding);
            ObjectNode concern=obj("binding",binding,"concerns",new Object[0],"intent",obj("text","询价"),"ai_action_suggestion",obj("text","报价"));
            ObjectNode score=obj("original_request_id","r1","binding",binding,"current_round_score",61,"initial_stage","LV1","current_stage","LV4");
            rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,reply),422,
                    "upstream analysis rejection remains a persistence failure");
            check(analysisPosts.get()==1,"one analysis submission attempt");
            JsonNode failed=JSON.readTree(Files.readString(receipts)).path(base+"|5|full-sales-analysis|1|r1");
            check(failed.path("persistence_status").asText().equals("failed")
                    &&failed.path("payload").path("analysis").path("recommended_script").asText().equals(reply),"failure keeps generated reply intact");

            ObjectNode body=obj("conversation_id","10","client_message_id","reply-r1","text",reply,
                    "expected_control_version",1,"expected_last_message_seq",1);
            JsonNode receipt=gateway.businessSend("1",body,3);
            check(receipt.path("status").asText().equals("visible")&&messagePosts.get()==1,"generated body sends after failed persistence");
            check(submitted.get().path("content").path("text").asText().equals(reply),"channel receives complete original body: "+length);
            check(gateway.businessMessages("1",Map.of()).path("items").get(1).path("content").asText().equals(reply),"independent official readback is identical");
            check(gateway.businessSend("1",body,3).equals(receipt)&&messagePosts.get()==1,"same request does not duplicate a message");
            ObjectNode changed=body.deepCopy();changed.put("text",reply.trim());
            rejected(()->gateway.businessSend("1",changed,3),409,"same message identity cannot change text");

            reception.set("HUMAN");ObjectNode next=body.deepCopy();next.put("client_message_id","reply-r2").put("expected_last_message_seq",2);
            rejected(()->gateway.businessSend("1",next,3),409,"HUMAN still denies automatic customer delivery");
            check(messagePosts.get()==1,"HUMAN guard runs before channel submission");
            reception.set("AUTO");sendFailure.set(503);
            rejected(()->gateway.businessSend("1",next,3),503,"actual channel failure remains unsent");
            check(lastSeq.get()==2&&history.size()==2,"failed send does not invent a customer-visible message");
            JsonNode pending=JSON.readTree(Files.readString(receipts)).path(base+"|5|web-3-2|1|reply-r2");
            check(!pending.has("receipt")&&!pending.has("upstream_receipt"),"failed channel submission has no fabricated delivery receipt");
        }finally {stub.stop(0);}
    }
}
