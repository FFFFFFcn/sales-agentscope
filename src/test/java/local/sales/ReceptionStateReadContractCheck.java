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

/** Loopback-only reception reads with no profile, analysis, model, or customer writes. */
public final class ReceptionStateReadContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final ArrayNode checks=JSON.createArrayNode();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode n=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return n;
    }
    private static void check(boolean valid,String label) {
        if(!valid)throw new AssertionError(label);checks.add(label);
    }
    @FunctionalInterface private interface Read { JsonNode get()throws Exception; }
    private static void rejects(Read read,int status,String label)throws Exception {
        try{read.get();throw new AssertionError(label);}
        catch(BusinessGateway.GatewayException expected){check(expected.status==status,label);}
    }
    private static final class Fixture implements AutoCloseable {
        final Path temp=Files.createTempDirectory("reception-state-read-");
        final Path auth=temp.resolve("auth.json"),receipts=temp.resolve("receipts.json"),store=temp.resolve("store.json");
        final HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        final AtomicReference<String> scenario=new AtomicReference<>("valid");
        final AtomicReference<Throwable> failure=new AtomicReference<>();
        final AtomicInteger customerGets=new AtomicInteger(),conversationGets=new AtomicInteger(),directoryGets=new AtomicInteger(),
                forbiddenGets=new AtomicInteger(),writes=new AtomicInteger(),modelCalls=new AtomicInteger();
        final ArrayNode requests=JSON.createArrayNode();
        final AtomicInteger controlVersion=new AtomicInteger(2);
        final AtomicReference<String> reception=new AtomicReference<>("HUMAN");
        final BusinessGateway gateway;
        final HarnessServer app;
        Fixture()throws Exception {
            stub.createContext("/",exchange->{
                try {
                    String method=exchange.getRequestMethod(),path=exchange.getRequestURI().getPath(),test=scenario.get();
                    synchronized(requests){requests.add(method+" "+path);}
                    if(!method.equals("GET")){writes.incrementAndGet();throw new AssertionError("unexpected write: "+method+" "+path);}
                    int status=200;JsonNode data;
                    if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","fixture employee");
                    else if(path.equals("/customer/1")) {
                        int reads=customerGets.incrementAndGet();
                        ObjectNode c=obj("customer_id","1","enterprise_id","5","owner_user_id","2","conversation_id","10",
                                "display_name","fixture customer","created_at","2026-10-18T00:00:00Z","avatar_url",null,
                                "current_profile_id","profile-changes-on-every-read-"+reads);
                        if(test.equals("missing-profile"))c.putNull("current_profile_id");
                        if(test.equals("cross-customer"))c.put("customer_id","2");
                        if(test.equals("cross-enterprise"))c.put("enterprise_id","other");
                        if(test.equals("cross-owner"))c.put("owner_user_id","other");
                        if(test.equals("legacy-owner"))c.remove("owner_user_id");
                        if(test.equals("missing-conversation")||test.equals("multiple-conversations")||test.equals("multiple-pages")
                                ||test.equals("absent-conversation")||test.equals("directory-503"))c.remove("conversation_id");
                        if(test.equals("customer-404"))status=404;
                        data=c;
                    } else if(path.equals("/conversation")) {
                        directoryGets.incrementAndGet();ArrayNode items=JSON.createArrayNode();int total=1;
                        if(test.equals("multiple-pages")) {
                            total=101;String query=exchange.getRequestURI().getQuery();
                            if(query.contains("page=2&")||query.endsWith("page=2"))items.add(obj("conversation_id","11","customer",obj("customer_id","1")));
                            else {
                                items.add(obj("conversation_id","10","customer",obj("customer_id","1")));
                                for(int i=1;i<100;i++)items.add(obj("conversation_id","other-"+i,"customer",obj("customer_id","other-"+i)));
                            }
                        } else if(test.equals("absent-conversation"))total=0;
                        else {
                            items.add(obj("conversation_id","10","customer",obj("customer_id","1")));
                            if(test.equals("multiple-conversations")){items.add(obj("conversation_id","11","customer",obj("customer_id","1")));total=2;}
                        }
                        if(test.equals("directory-503"))status=503;
                        data=obj("items",items,"total",total);
                    } else if(path.equals("/conversation/10")) {
                        conversationGets.incrementAndGet();ObjectNode chat=obj("conversation_id","10","customer",obj("customer_id","1"),
                                "enterprise_id","5","reception_mode",reception.get(),"control_version",controlVersion.get(),
                                "current_profile",null,"unread_count",3,"last_message_seq",0);
                        if(test.equals("missing-message-watermark"))chat.remove("last_message_seq");
                        if(test.equals("wrong-conversation"))chat.put("conversation_id","11");
                        if(test.equals("wrong-chat-customer"))((ObjectNode)chat.path("customer")).put("customer_id","2");
                        if(test.equals("conflicting-chat-customer"))chat.put("customer_id","2");
                        if(test.equals("wrong-chat-enterprise"))chat.put("enterprise_id","other");
                        if(test.equals("bad-version"))chat.put("control_version",0);
                        if(test.equals("text-version"))chat.put("control_version","2");
                        if(test.equals("unsafe-version"))chat.put("control_version",9007199254740992L);
                        if(test.equals("overflow-version"))chat.put("control_version",new java.math.BigInteger("18446744073709551618"));
                        if(test.equals("bad-mode"))chat.put("reception_mode","UNKNOWN");
                        if(test.equals("conversation-503"))status=503;
                        data=chat;
                    } else {forbiddenGets.incrementAndGet();throw new AssertionError("unexpected analysis/profile/message read: "+path);}
                    byte[] bytes=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
                    exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
                } catch(Throwable error) {failure.compareAndSet(null,error);exchange.sendResponseHeaders(500,-1);}
                finally {exchange.close();}
            });
            Files.writeString(auth,obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort(),
                    "expected_enterprise_id","5","expected_user_id","2").toString());
            gateway=new BusinessGateway(auth,"fixture-token",receipts);
            HarnessServer.ReplyRunner noModel=(a,b,c,d)->{modelCalls.incrementAndGet();throw new AssertionError("model called");};
            app=new HarnessServer(gateway,store,noModel,noModel,noModel);
            stub.start();
        }
        JsonNode read()throws Exception {return app.dispatch("GET","/api/business/customers/1/reception-state",Map.of(),obj());}
        byte[] stored()throws Exception {return Files.exists(store)?JSON.writeValueAsBytes(HarnessStateStore.read(store)):null;}
        void reject(String name,int status)throws Exception {scenario.set(name);rejects(this::read,status,name+" is rejected");}
        @Override public void close(){app.shutdown();stub.stop(0);}
    }
    public static void main(String[] args)throws Exception {
        try(Fixture f=new Fixture()) {
            byte[] before=f.stored();JsonNode value=f.read();
            check(value.path("identity").path("user_id").asText().equals("2")&&value.path("identity").path("enterprise_id").asText().equals("5")
                    &&!value.path("identity").path("connection_id").asText().isBlank(),"response retains verified employee identity");
            check(value.path("customer").path("customer_id").asText().equals("1")&&value.path("customer").path("display_name").asText().equals("fixture customer")
                    &&value.path("customer").path("reception_mode").asText().equals("human"),"customer summary uses current business fields");
            check(value.path("messages").path("source_kind").asText().equals("business_api")&&value.path("messages").path("conversation_id").asText().equals("10")
                    &&value.path("messages").path("customer_id").asText().equals("1")&&value.path("messages").path("control_version").asInt()==2
                    &&value.path("messages").path("reception_mode").asText().equals("human"),"messages binding uses independent conversation GET");
            check(!value.has("panel")&&!value.has("analysis"),"response has no panel or analysis payload");
            int reads=f.conversationGets.get();f.controlVersion.set(3);f.reception.set("AUTO");value=f.read();
            check(f.conversationGets.get()==reads+1&&value.path("messages").path("control_version").asInt()==3
                    &&value.path("messages").path("reception_mode").asText().equals("ai"),"later reads observe live reception changes without a cached state");
            f.controlVersion.set(4);f.reception.set("HUMAN");
            f.scenario.set("missing-profile");check(f.read().path("messages").path("control_version").asInt()==4,"missing profile does not block reception read");
            f.scenario.set("missing-message-watermark");check(f.read().path("messages").path("control_version").asInt()==4,"reception read does not depend on message watermarks");
            f.scenario.set("changing-profile");for(int i=0;i<3;i++)check(f.read().path("messages").path("reception_mode").asText().equals("human"),"changing profile read "+(i+1)+" is independent");
            try(BusinessGateway.ReadBatch earlier=f.gateway.readBatch()) {
                JsonNode cached=f.gateway.route("GET","/api/business/customers/1/conversation",Map.of(),obj());
                check(cached.path("control_version").asInt()==4,"outer read batch starts with earlier control version");
                f.controlVersion.set(5);f.reception.set("AUTO");
                check(f.read().path("messages").path("control_version").asInt()==5,"reception endpoint bypasses earlier read-batch cache");
                check(f.gateway.route("GET","/api/business/customers/1/conversation",Map.of(),obj()).path("control_version").asInt()==4,
                        "independent reception read preserves the caller's existing batch");
            }
            f.scenario.set("legacy-owner");check(f.read().path("customer").path("customer_id").asText().equals("1"),"legacy customer without owner field keeps authenticated customer visibility contract");
            f.scenario.set("missing-conversation");check(f.read().path("messages").path("conversation_id").asText().equals("10"),"missing conversation ID is discovered from employee-visible directory");
            int beforeConversation=f.conversationGets.get();f.reject("multiple-conversations",409);
            check(f.conversationGets.get()==beforeConversation,"ambiguous directory never selects an arbitrary conversation");
            int beforeDirectory=f.directoryGets.get();f.reject("multiple-pages",409);
            check(f.directoryGets.get()==beforeDirectory+2,"directory uniqueness is checked beyond the first matching page");
            f.reject("absent-conversation",502);f.reject("directory-503",503);
            f.reject("cross-customer",502);f.reject("cross-enterprise",403);f.reject("cross-owner",403);
            f.reject("wrong-conversation",502);f.reject("wrong-chat-customer",502);f.reject("conflicting-chat-customer",502);f.reject("wrong-chat-enterprise",403);
            f.reject("bad-version",502);f.reject("text-version",502);f.reject("unsafe-version",502);f.reject("overflow-version",502);f.reject("bad-mode",502);
            f.reject("customer-404",404);f.reject("conversation-503",503);
            f.scenario.set("valid");Path mismatch=f.temp.resolve("wrong-identity.json");
            Files.writeString(mismatch,obj("base_url","http://127.0.0.1:"+f.stub.getAddress().getPort(),"expected_user_id","other").toString());
            BusinessGateway wrongIdentity=new BusinessGateway(mismatch,"fixture-token",f.temp.resolve("unused-receipts.json"));
            rejects(()->wrongIdentity.route("GET","/api/business/customers/1/reception-state",Map.of(),obj()),403,"mismatched authenticated employee is rejected");
            check(java.util.Arrays.equals(before,f.stored()),"reception GET does not write Harness durable state");
            check(!Files.exists(f.receipts),"reception GET does not create business write receipts");
            check(f.writes.get()==0&&f.modelCalls.get()==0,"zero upstream business writes or model calls");
            check(f.forbiddenGets.get()==0&&f.failure.get()==null,"zero profile, analysis, message, dynamics, or unexpected requests");
            ObjectNode evidence=obj("status","passed","scope","isolated loopback stub and temporary stores","checks",checks,
                    "customer_gets",f.customerGets.get(),"conversation_gets",f.conversationGets.get(),"directory_gets",f.directoryGets.get(),
                    "profile_analysis_message_gets",f.forbiddenGets.get(),"business_writes",f.writes.get(),"model_calls",f.modelCalls.get(),"requests",f.requests);
            if(args.length>0){Path output=Path.of(args[0]);Files.createDirectories(output.toAbsolutePath().getParent());Files.writeString(output,JSON.writerWithDefaultPrettyPrinter().writeValueAsString(evidence)+"\n");}
            System.out.println("ReceptionStateReadContractCheck passed: "+checks.size()+" checks; loopback stub only, no profile reads, real API, customer writes, or model calls.");
        }
    }
}
