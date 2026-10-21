package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Temporary stores and loopback-only stub; no customer, credential or model access. */
public final class HumanHandoffNotificationContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final ArrayNode checks=JSON.createArrayNode(),notifications=JSON.createArrayNode();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode n=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return n;
    }
    private static void check(boolean valid,String label) {
        if(!valid)throw new AssertionError(label);
        checks.add(label);
    }
    private static Object call(Method method,Object target,Object... args)throws Exception {
        try{return method.invoke(target,args);}
        catch(InvocationTargetException failure) {
            if(failure.getCause() instanceof Exception cause)throw cause;
            throw failure;
        }
    }
    private static List<JsonNode> handoffs(BlockingQueue<String> wire)throws Exception {
        var result=new java.util.ArrayList<JsonNode>();
        for(String frame:wire)if(frame.startsWith("event: activity\ndata: ")) {
            JsonNode data=JSON.readTree(frame.substring("event: activity\ndata: ".length()).trim());
            if(data.path("kind").asText().equals("human_handoff_confirmed"))result.add(data);
        }
        return result;
    }
    private static void none(BlockingQueue<String> wire,String label)throws Exception {
        check(handoffs(wire).isEmpty(),label);wire.clear();
    }
    private static JsonNode one(BlockingQueue<String> wire,int version,String label)throws Exception {
        List<JsonNode> events=handoffs(wire);check(events.size()==1,label);
        JsonNode event=events.getFirst();
        check(event.path("customer_id").asText().equals("1")&&event.path("conversation_id").asText().equals("10")
                &&event.path("enterprise_id").asText().equals("5")&&event.path("user_id").asText().equals("2")
                &&event.path("control_version").asInt()==version&&event.path("reception_mode").asText().equals("human")
                &&event.path("previous_reception_mode").asText().equals("ai")
                &&!event.path("connection_id").asText().isBlank()
                &&!event.path("event_id").asText().isBlank(),label+": complete identity and transition");
        Instant.parse(event.path("occurred_at").asText());notifications.add(event);wire.clear();return event;
    }

    private static final class Fixture implements AutoCloseable {
        final Path temp=Files.createTempDirectory("human-handoff-notification-");
        final Path store=temp.resolve("store.json"),auth=temp.resolve("stub-config.json"),receipts=temp.resolve("receipts.json");
        final AtomicReference<String> mode=new AtomicReference<>("AUTO"),fault=new AtomicReference<>("");
        final AtomicReference<Throwable> failure=new AtomicReference<>();
        final AtomicInteger version=new AtomicInteger(1),manualPosts=new AtomicInteger(),rulePosts=new AtomicInteger(),modelCalls=new AtomicInteger();
        final Map<String,JsonNode> ruleReceipts=new java.util.concurrent.ConcurrentHashMap<>(),ruleBodies=new java.util.concurrent.ConcurrentHashMap<>();
        final HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        final BlockingQueue<String> wire=new LinkedBlockingQueue<>();
        final Method bind=HarnessServer.class.getDeclaredMethod("bindBusiness",String.class);
        final Method emotion=HarnessServer.class.getDeclaredMethod("applyEmotionReception",String.class,String.class,ObjectNode.class);
        final Method activity=HarnessServer.class.getDeclaredMethod("humanHandoffActivity",JsonNode.class,ObjectNode.class,JsonNode.class);
        HarnessServer app;
        Fixture()throws Exception {
            bind.setAccessible(true);emotion.setAccessible(true);activity.setAccessible(true);
            stub.createContext("/",exchange->{
                try {
                    String path=exchange.getRequestURI().getPath();
                    JsonNode body=exchange.getRequestMethod().equals("GET")?obj():JSON.readTree(exchange.getRequestBody());
                    JsonNode data=obj();int status=200;
                    if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
                    else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
                    else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",mode.get(),"control_version",version.get(),"last_message_seq",0);
                    else if(path.equals("/conversation/reception/10")) {
                        manualPosts.incrementAndGet();
                        if(fault.get().equals("manual-failure"))status=503;
                        else {
                            check(body.path("expected_control_version").asInt()==version.get(),"stub manual CAS");
                            boolean changed=!mode.get().equals(body.path("reception_mode").asText());
                            if(changed){mode.set(body.path("reception_mode").asText());version.incrementAndGet();}
                            data=obj("reception_mode",mode.get(),"control_version",version.get(),"changed",changed);
                            if(fault.get().equals("manual-later-auto")){mode.set("AUTO");version.incrementAndGet();}
                        }
                    } else if(path.equals("/conversation/human-reception/10")) {
                        rulePosts.incrementAndGet();String event=body.path("event_key").asText();data=ruleReceipts.get(event);
                        if(data==null) {
                            check(body.path("expected_control_version").asInt()==version.get(),"stub rule CAS");
                            boolean changed=!mode.get().equals("HUMAN");
                            if(changed){mode.set("HUMAN");version.incrementAndGet();}
                            data=obj("reception_mode","HUMAN","control_version",version.get(),"changed",changed);
                            ruleReceipts.put(event,data.deepCopy());ruleBodies.put(event,body.deepCopy());
                        } else check(ruleBodies.get(event).equals(body),"permanent rule event preserves original payload");
                        if(fault.get().equals("rule-lost-response"))status=503;
                        if(fault.get().equals("rule-later-auto")){mode.set("AUTO");version.incrementAndGet();}
                    } else throw new AssertionError("unexpected upstream path: "+path);
                    byte[] bytes=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
                    exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
                } catch(Throwable error) {
                    failure.compareAndSet(null,error);exchange.sendResponseHeaders(500,-1);
                } finally {exchange.close();}
            });
            stub.start();Files.writeString(auth,obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort()).toString());
            start();
        }
        void start()throws Exception {
            HarnessServer.ReplyRunner noModel=(a,b,c,d)->{modelCalls.incrementAndGet();throw new AssertionError("model called");};
            app=new HarnessServer(new BusinessGateway(auth,"fixture-token",receipts),store,noModel,noModel,noModel);
            var field=HarnessServer.class.getDeclaredField("listeners");field.setAccessible(true);
            @SuppressWarnings("unchecked") var listeners=(List<BlockingQueue<String>>)field.get(app);listeners.add(wire);
        }
        ObjectNode current()throws Exception {return (ObjectNode)call(bind,app,"1");}
        JsonNode patch(String requested)throws Exception {
            return app.dispatch("PATCH","/api/business/customers/1/reception",Map.of(),obj("reception_mode",requested,
                    "expected_control_version",version.get(),"reason","isolated notification fixture"));
        }
        ObjectNode job(String request)throws Exception {
            ObjectNode c=current(),task=obj("request_id",request,"phase","processing","through_seq",0,
                    "control_version",version.get(),"business_control_version",version.get(),"auto_delivery_allowed",mode.get().equals("AUTO"));
            c.withObject("jobs").set(request,task);c.put("last_job",request);return task;
        }
        void emotion(String request,String text)throws Exception {
            call(emotion,app,current().path("scope").asText(),request,obj("emotion_summary",obj("text",text,"evidence",new String[]{"isolated fixture"})));
        }
        void healthy(){check(failure.get()==null,"stub has no unexpected requests");}
        @Override public void close(){app.shutdown();stub.stop(0);}
    }

    public static void main(String[] args)throws Exception {
        try(Fixture f=new Fixture()) {
            f.current();none(f.wire,"first AUTO binding does not notify");
            f.mode.set("HUMAN");f.version.incrementAndGet();f.current();none(f.wire,"first observed HUMAN or refresh does not notify");
            f.patch("AUTO");none(f.wire,"manual AUTO does not notify");
            f.patch("HUMAN");JsonNode manual=one(f.wire,f.version.get(),"confirmed manual transition publishes once");
            f.patch("HUMAN");none(f.wire,"duplicate already-HUMAN patch does not notify");
            f.current();f.current();none(f.wire,"ordinary readback never replays notification");

            f.patch("AUTO");f.wire.clear();f.fault.set("manual-failure");
            try{f.patch("HUMAN");throw new AssertionError("failed PATCH accepted");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==503,"manual failure remains failed");}
            none(f.wire,"failed transition does not notify");
            f.fault.set("manual-later-auto");f.patch("HUMAN");none(f.wire,"manual receipt followed by AUTO readback does not notify");
            f.fault.set("");f.job("neutral");f.emotion("neutral","平静");none(f.wire,"ordinary emotion check does not notify");

            ObjectNode task=f.job("angry");f.emotion("angry","愤怒");JsonNode angry=one(f.wire,f.version.get(),"confirmed anger rule publishes once");
            check(!task.path("auto_delivery_allowed").asBoolean(),"anger keeps automatic delivery disabled");
            check(!manual.path("event_id").equals(angry.path("event_id")),"new control version has a distinct event ID");
            f.emotion("angry","愤怒");none(f.wire,"duplicate emotion completion does not notify");
            int rules=f.rulePosts.get();f.job("already-human");f.emotion("already-human","愤怒");
            none(f.wire,"already HUMAN anger does not notify");check(f.rulePosts.get()==rules,"already HUMAN skips new rule transition");

            // Re-evaluate the exact receipt to verify durable de-duplication, including restart.
            JsonNode before=task.path("handoff_boundary").deepCopy(),receipt=task.path("handoff_receipt").deepCopy();
            check(call(f.activity,f.app,before,f.current(),receipt)==null,"same confirmed receipt stays deduplicated");
            check(call(f.activity,f.app,((ObjectNode)before.deepCopy()).put("account_id","other"),f.current(),receipt)==null,
                    "receipt from another employee cannot notify");
            check(call(f.activity,f.app,((ObjectNode)before.deepCopy()).put("conversation_id","other"),f.current(),receipt)==null,
                    "receipt from another conversation cannot notify");
            f.app.shutdown();f.start();f.current();none(f.wire,"restart binding does not notify");
            check(call(f.activity,f.app,before,f.current(),receipt)==null,"persisted event ID prevents replay after restart");

            f.patch("AUTO");f.wire.clear();f.job("stale");f.fault.set("rule-later-auto");f.emotion("stale","愤怒");
            none(f.wire,"stale rule receipt with later AUTO does not notify");
            f.fault.set("");ObjectNode pending=f.job("recover");f.fault.set("rule-lost-response");
            try{f.emotion("recover","愤怒");throw new AssertionError("lost rule response accepted");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==503,"lost committed response remains pending");}
            none(f.wire,"unconfirmed committed rule does not notify");
            check(pending.path("handoff_status").asText().equals("pending"),"pending original event is preserved");
            f.fault.set("");f.emotion("recover","愤怒");one(f.wire,f.version.get(),"recovering original confirmed transition publishes once");
            f.emotion("recover","愤怒");none(f.wire,"recovered completion does not replay");

            f.patch("AUTO");f.wire.clear();f.patch("HUMAN");one(f.wire,f.version.get(),"later new control version can notify again");
            f.healthy();check(f.modelCalls.get()==0,"zero model calls and zero customer message writes");
            ObjectNode evidence=obj("status","passed","scope","isolated loopback stub and temporary stores","checks",checks,
                    "notifications",notifications,"model_calls",f.modelCalls.get(),"manual_posts",f.manualPosts.get(),"rule_posts",f.rulePosts.get());
            if(args.length>0){Path output=Path.of(args[0]);Files.createDirectories(output.toAbsolutePath().getParent());Files.writeString(output,JSON.writerWithDefaultPrettyPrinter().writeValueAsString(evidence)+"\n");}
            System.out.println("HumanHandoffNotificationContractCheck passed: "+checks.size()+" checks, "+notifications.size()+" confirmed handoffs; temporary stub only, no real API or model calls.");
        }
    }
}
