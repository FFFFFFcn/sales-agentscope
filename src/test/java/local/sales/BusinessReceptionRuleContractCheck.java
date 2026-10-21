package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated upstream fixture: unified modes, durable rule events and reply delivery guards. */
public final class BusinessReceptionRuleContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode result=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)result.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return result;
    }
    private static void check(boolean valid,String message) { if(!valid)throw new AssertionError(message); }
    private static void fails(Runnable action,int status,String message) {
        try { action.run();throw new AssertionError(message); }
        catch(BusinessGateway.GatewayException expected) { check(expected.status==status,message+": "+expected.status); }
    }
    public static void main(String[] args) throws Exception {
        AtomicReference<String> mode=new AtomicReference<>("AUTO"),fault=new AtomicReference<>("");
        AtomicInteger version=new AtomicInteger(1),seq=new AtomicInteger(1),rulePosts=new AtomicInteger(),messagePosts=new AtomicInteger();
        AtomicBoolean loseRuleResponse=new AtomicBoolean();
        Map<String,JsonNode> ruleReceipts=new ConcurrentHashMap<>(),ruleBodies=new ConcurrentHashMap<>(),messageReceipts=new ConcurrentHashMap<>();
        var history=JSON.createArrayNode();
        history.add(obj("conversation_id","10","message_id","m1","message_key","mk1","seq",1,"sender_type",1,
                "message_type",1,"customer_profile_id","p1","content",obj("text","客户发言")));
        HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        stub.createContext("/",ex->{
            try {
                String path=ex.getRequestURI().getPath();int status=200;JsonNode result=obj();
                byte[] request=ex.getRequestBody().readAllBytes();JsonNode body=request.length==0?obj():JSON.readTree(request);
                if(path.equals("/employee/me"))result=obj("user_id","2","enterprise_id","5");
                else if(path.equals("/customer/1"))result=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
                else if(path.equals("/conversation/10"))result=obj("conversation_id","10","customer_id","1","reception_mode",mode.get(),
                        "control_version",version.get(),"last_message_seq",seq.get());
                else if(path.equals("/conversation/messages/10")) {
                    var rows=JSON.createArrayNode();for(int i=history.size()-1;i>=0;i--)rows.add(history.get(i));
                    result=obj("items",rows,"has_more",false,"next_before_seq",null);
                } else if(path.equals("/conversation/message/sync")) {
                    messagePosts.incrementAndGet();String key=body.path("message_key").asText();result=messageReceipts.get(key);
                    if(result==null) {
                        int next=seq.incrementAndGet();String message="m"+next;
                        history.add(obj("conversation_id","10","message_id",message,"message_key",key,"seq",next,
                                "sender_type",body.path("sender_type"),"sender_user_id",body.path("sender_user_id"),"message_type",1,
                                "customer_profile_id",body.path("customer_profile_id"),"content",body.path("content")));
                        result=obj("conversation_id","10","message_id",message,"seq",next,"customer_profile_id","p1","created",true);
                        messageReceipts.put(key,result);
                    }
                } else if(path.equals("/conversation/human-reception/10")) {
                    rulePosts.incrementAndGet();String event=body.path("event_key").asText();result=ruleReceipts.get(event);
                    if(result!=null) {
                        if(!ruleBodies.get(event).equals(body))status=409;
                    } else if(body.path("expected_control_version").asInt()!=version.get())status=409;
                    else {
                        boolean changed=!mode.get().equals("HUMAN");
                        if(changed){mode.set("HUMAN");version.incrementAndGet();}
                        result=obj("reception_mode","HUMAN","control_version",version.get(),"changed",changed,"mode_changed_at",null);
                        ruleReceipts.put(event,result.deepCopy());ruleBodies.put(event,body.deepCopy());
                    }
                    if(fault.get().equals("readback-mode"))mode.set("AUTO");
                    if(fault.get().equals("receipt-version"))((ObjectNode)result).put("control_version",version.get()+5);
                    if(loseRuleResponse.getAndSet(false)){ex.close();return;}
                } else status=404;
                byte[] bytes=obj("code",status,"data",result).toString().getBytes(StandardCharsets.UTF_8);
                ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
            } catch(Throwable error) { error.printStackTrace();ex.sendResponseHeaders(500,-1); }
            finally { ex.close(); }
        });
        stub.start();Path temp=Files.createTempDirectory("business-reception-rule-check-");
        Path auth=temp.resolve("auth.json"),receipts=temp.resolve("receipts.json");
        Files.writeString(auth,obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort()).toString());
        try {
            BusinessGateway gateway=new BusinessGateway(auth,"fixture-token",receipts);
            JsonNode ai=obj("conversation_id","10","client_message_id","reply-ai","text","自动回复",
                    "expected_control_version",1,"expected_last_message_seq",1);
            check(gateway.businessSend("1",ai,3).path("status").asText().equals("visible"),"AUTO permits sender 3");
            check(messagePosts.get()==1,"one automatic delivery");
            fails(()->gateway.businessSend("1",obj("conversation_id","10","client_message_id","manual-blocked","text","人工回复",
                    "expected_control_version",1,"expected_last_message_seq",seq.get()),2),409,"AUTO rejects sender 2");
            ObjectNode anger=obj("event_key","anger-event-1","rule_code","emotion_angry","reason","愤怒","expected_control_version",1L);
            JsonNode changed=gateway.businessRuleHumanReception("1",anger);
            check(changed.path("changed").asBoolean() && changed.path("readback").path("reception_mode").asText().equals("human")
                    && changed.path("readback").path("control_version").asInt()==2 && !changed.path("stale_event").asBoolean(),"rule independently confirms HUMAN");
            check(ruleBodies.get("anger-event-1").path("enterprise_id").asText().equals("5"),"enterprise supplied by verified identity");
            fails(()->gateway.businessSend("1",obj("conversation_id","10","client_message_id","angry-ai","text","不得发送",
                    "expected_control_version",2,"expected_last_message_seq",seq.get()),3),409,"HUMAN blocks automatic reply");
            fails(()->gateway.businessSend("1",obj("conversation_id","10","client_message_id","stale-manual","text","人工回复",
                    "expected_control_version",1,"expected_last_message_seq",seq.get()),2),409,"manual reply preserves control CAS");
            fails(()->gateway.businessSend("1",obj("conversation_id","10","client_message_id","stale-seq","text","人工回复",
                    "expected_control_version",2,"expected_last_message_seq",1),2),409,"manual reply preserves message CAS");
            check(messagePosts.get()==1,"mode/CAS blocks before POST");
            check(gateway.businessSend("1",obj("conversation_id","10","client_message_id","manual-ok","text","人工回复",
                    "expected_control_version",2,"expected_last_message_seq",seq.get()),2).path("status").asText().equals("visible"),"HUMAN permits employee delivery");
            gateway.businessSend("1",ai,3);check(messagePosts.get()==2,"existing automatic receipt replay never sends again in HUMAN");
            gateway.businessRuleHumanReception("1",anger);check(rulePosts.get()==1,"saved rule receipt avoids repeat POST");
            fails(()->gateway.businessRuleHumanReception("1",anger.deepCopy().put("reason","更换内容")),409,"rule identity cannot change");
            mode.set("AUTO");version.incrementAndGet();
            BusinessGateway restarted=new BusinessGateway(auth,"fixture-token",receipts);
            JsonNode stale=restarted.businessRuleHumanReception("1",anger);
            check(stale.path("stale_event").asBoolean() && stale.path("readback").path("reception_mode").asText().equals("ai")
                    && rulePosts.get()==1 && mode.get().equals("AUTO"),"restart replay cannot reverse later AUTO");
            fails(()->restarted.businessRuleHumanReception("1",anger.deepCopy().put("event_key","new-stale")),409,"new stale event cannot POST");
            // A crash may leave only the original pending request. Recover that exact
            // permanent upstream event, including after a later manual AUTO action.
            ObjectNode durable=(ObjectNode)JSON.readTree(Files.readString(receipts));
            durable.elements().forEachRemaining(entry->{if(entry.path("payload").path("event_key").asText().equals("anger-event-1"))((ObjectNode)entry).remove("upstream_receipt");});
            Files.writeString(receipts,durable.toString());
            stale=new BusinessGateway(auth,"fixture-token",receipts).businessRuleHumanReception("1",anger);
            check(stale.path("stale_event").asBoolean() && rulePosts.get()==2 && mode.get().equals("AUTO"),"pending permanent event replay preserves later AUTO");
            fails(()->restarted.businessRuleHumanReception("1",obj("event_key","cross-enterprise","rule_code","emotion_angry","reason","愤怒",
                    "expected_control_version",version.get(),"enterprise_id","other")),403,"reject other enterprise");
            fails(()->restarted.businessRuleHumanReception("1",obj("event_key","cross-conversation","rule_code","emotion_angry","reason","愤怒",
                    "expected_control_version",version.get(),"conversation_id","other")),409,"reject other conversation");
            ObjectNode alreadyHuman=obj("event_key","anger-event-2","rule_code","emotion_angry","reason","愤怒","expected_control_version",version.get());
            restarted.businessRuleHumanReception("1",alreadyHuman);
            int humanVersion=version.get();
            JsonNode unchanged=restarted.businessRuleHumanReception("1",alreadyHuman.deepCopy().put("event_key","anger-event-3").put("expected_control_version",humanVersion));
            check(!unchanged.path("changed").asBoolean() && version.get()==humanVersion,"HUMAN event stays idempotent without control increment");
            mode.set("AUTO");version.incrementAndGet();loseRuleResponse.set(true);
            ObjectNode lost=obj("event_key","lost-response","rule_code","emotion_angry","reason","愤怒","expected_control_version",version.get());
            fails(()->restarted.businessRuleHumanReception("1",lost),503,"lost committed response stays pending");
            mode.set("AUTO");version.incrementAndGet();
            JsonNode recovered=new BusinessGateway(auth,"fixture-token",receipts).businessRuleHumanReception("1",lost);
            check(recovered.path("stale_event").asBoolean() && mode.get().equals("AUTO"),"lost committed response recovers without reversing manual AUTO");
            mode.set("AUTO");version.incrementAndGet();fault.set("readback-mode");
            ObjectNode unconfirmed=obj("event_key","bad-readback","rule_code","emotion_angry","reason","愤怒","expected_control_version",version.get());
            fails(()->restarted.businessRuleHumanReception("1",unconfirmed),502,"success response needs independent matching readback");
            fault.set("receipt-version");mode.set("AUTO");version.incrementAndGet();
            ObjectNode invalid=obj("event_key","bad-receipt","rule_code","emotion_angry","reason","愤怒","expected_control_version",version.get());
            fails(()->restarted.businessRuleHumanReception("1",invalid),502,"reject impossible rule version");
            System.out.println("BusinessReceptionRuleContractCheck passed: AUTO/HUMAN send guards, sender identity, CAS, durable rule idempotency, restart and pending event replay, later AUTO preservation, identity checks, receipt and independent readback validation.");
        } finally { stub.stop(0); }
    }
}
