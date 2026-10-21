package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** Isolated upstream and injected runners. Does not load live credentials or call a model. */
public final class CreateScoreInitializationContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode value=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)value.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return value;
    }
    private static void check(boolean good,String label) { if(!good)throw new AssertionError(label); }
    private static final ObjectNode EMPTY=obj("behaviors",new JsonNode[0],"upgrade_signals",new JsonNode[0],"downgrade_signals",new JsonNode[0]);
    private static final class Customer {
        final String id,pid,cid;
        final ObjectNode profile,context,dynamic;
        JsonNode lastPayload;
        int posts;
        Customer(String id,String scene) {
            this.id=id;pid="p"+id;cid="c"+id;
            ObjectNode target=obj("repurchase_target_id","T","core_product_id","P","cycle_product_id","P","version_no",1,
                    "products",new JsonNode[]{obj("product_id","P","name","fixture product","specification","1 unit")});
            var orders=JSON.createArrayNode();
            if(!scene.equals("new")) {
                Instant now=Instant.now();
                orders.add(obj("order_id","order-"+id,"source_scope","fixture","paid_at",now.minusSeconds(86400).toString(),
                        "received_at",scene.equals("unreceived")?null:now.minusSeconds(scene.equals("outside")?864000:3600).toString(),
                        "products",new JsonNode[]{obj("product_id","P","quantity",2)}));
            }
            profile=obj("profile_id",pid,"customer_id",id,"enterprise_id","5","version_no",1,"ended_at",null,
                    "repurchase_target_id","T","target_snapshot",target,"orders",orders,"initial_stage",null,"current_stage",null);
            context=obj("profile_id",pid,"profile_version",1,"analysis_revision",0,"conversation_id",cid,"control_version",1,"through_message_key",null);
            dynamic=obj("profile_id",pid,"analysis_status","NOT_ANALYZED","repurchase_target",target,"sync_context",context,
                    "initial_stage",null,"current_stage",null,"current_round_score",null);
        }
    }
    public static void main(String[] args) throws Exception {
        Path temp=Files.createTempDirectory("create-score-contract-");
        Path auth=temp.resolve("auth.json"),receipts=temp.resolve("receipts.json");
        AtomicInteger creates=new AtomicInteger(),models=new AtomicInteger(),unexpected=new AtomicInteger();
        AtomicBoolean rejectPost=new AtomicBoolean(),rejectReadback=new AtomicBoolean();
        Map<String,Customer> customers=new ConcurrentHashMap<>();
        Map<String,String> requests=new ConcurrentHashMap<>();
        HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        stub.createContext("/",ex->{
            int status=200;JsonNode data=JSON.nullNode();
            try {
                String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
                byte[] bytes=ex.getRequestBody().readAllBytes();JsonNode body=bytes.length==0?obj():JSON.readTree(bytes);
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","fixture employee");
                else if(path.equals("/repurchase-target/T"))data=obj("repurchase_target_id","T","enabled",true,"products",new JsonNode[]{obj("product_id","P","name","fixture product","specification","1 unit")});
                else if(path.equals("/demo/customers")) {
                    String request=body.path("request_id").asText();String id=requests.get(request);
                    if(id==null) {
                        id=""+creates.incrementAndGet();requests.put(request,id);
                        String name=body.path("wechat_name").asText();String scene=name.contains("outside")?"outside":name.contains("unreceived")?"unreceived":body.path("initial_scene").asText().equals("FIRST_CONSULTATION")?"new":"inside";
                        customers.put(id,new Customer(id,scene));
                    }
                    Customer c=customers.get(id);data=obj("customer_id",id,"profile_id",c.pid,"conversation_id",c.cid,"created",true);
                } else if(path.startsWith("/customer-profile/")) {
                    String pid=path.substring("/customer-profile/".length());Customer c=customers.values().stream().filter(v->v.pid.equals(pid)).findFirst().orElseThrow();data=c.profile;
                } else if(path.startsWith("/conversation/messages/"))data=obj("items",new JsonNode[0],"has_more",false,"next_before_seq",null);
                else if(path.startsWith("/conversation/")) {
                    String cid=path.substring("/conversation/".length());Customer c=customers.values().stream().filter(v->v.cid.equals(cid)).findFirst().orElseThrow();
                    data=obj("conversation_id",cid,"customer",obj("customer_id",c.id),"reception_mode","AUTO","control_version",1,"last_message_seq",0);
                } else if(path.startsWith("/customer/realtime-dynamics/")) {
                    Customer c=customers.get(path.substring("/customer/realtime-dynamics/".length()));c.posts++;
                    if(c.lastPayload!=null)check(c.lastPayload.equals(body),"recovery must retain exact original payload");
                    c.lastPayload=body.deepCopy();
                    if(rejectPost.get())status=503;
                    else {
                        ObjectNode analysis=(ObjectNode)body.path("analysis");c.dynamic.setAll(analysis);
                        c.dynamic.setAll((ObjectNode)body.path("stage_assessment"));
                        c.dynamic.put("analysis_status","READY");c.context.put("profile_version",2).put("analysis_revision",1);c.dynamic.set("sync_context",c.context);c.profile.put("version_no",2);
                        c.profile.set("initial_stage",body.path("stage_assessment").path("initial_stage"));c.profile.set("current_stage",body.path("stage_assessment").path("current_stage"));
                        data=obj("request_id",body.path("request_id"),"profile_id",c.pid,"profile_version",2,"analysis_revision",1,"saved",true);
                    }
                } else if(path.startsWith("/customer/")&&path.endsWith("/realtime-dynamics")) {
                    String id=path.substring("/customer/".length(),path.length()-"/realtime-dynamics".length());Customer c=customers.get(id);
                    if(rejectReadback.get()&&c.lastPayload!=null)status=503;else data=c.dynamic;
                } else if(path.startsWith("/customer/")) {
                    Customer c=customers.get(path.substring("/customer/".length()));
                    data=obj("customer_id",c.id,"enterprise_id","5","conversation_id",c.cid,"current_profile_id",c.pid,
                            "current_repurchase_target_id","T","created_at",Instant.now().toString(),"is_demo",true,"diseases",new JsonNode[0]);
                } else {status=404;unexpected.incrementAndGet();}
                byte[] out=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);ex.sendResponseHeaders(status,out.length);ex.getResponseBody().write(out);
            } catch(Throwable error) {error.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}
        });
        stub.start();Files.writeString(auth,obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(auth,"fixture-token",receipts);
        try {
            for(String scene:new String[]{"new","inside","outside","unreceived"}) {
                String request="create-"+scene;ObjectNode body=createBody(request,scene);
                JsonNode created=gateway.route("POST","/api/business/demo-customers",Map.of(),body);
                check(created.path("score_initialization_required").asBoolean(),"new receipt requires initialization");
                check(status(gateway,request).path("status").asText().equals("pending"),"create alone is pending");
                JsonNode record=gateway.initializeCreatedScore(request);int expected=scene.equals("new")?0:scene.equals("inside")?61:41;
                String level=expected==0?"LV1":expected==61?"LV4":"LV3";
                check(record.path("persistence_status").asText().equals("saved"),"independent business GET verifies persistence");
                check(record.path("result").path("initial_score").asInt()==expected&&record.path("result").path("current_round_score").asInt()==expected,"creation initializes deterministic score: "+scene);
                check(record.path("readback").path("current_round_score").asInt()==expected&&record.path("readback").path("current_stage").asText().equals(level),"score and stage exist before first customer message");
                check(record.path("result").path("ledger").path("rounds").isEmpty(),"initialization does not manufacture dialogue rounds");
                JsonNode analysis=record.path("payload").path("analysis");
                for(String field:new String[]{"emotion_score","purchase_intent_score","predicted_repurchase_rate"})check(analysis.path(field).isNull(),"initialization does not infer "+field);
                check(analysis.path("customer_states").isEmpty(),"initialization has no customer-state extraction");
                check(status(gateway,request).path("status").asText().equals("pending"),"business saved does not imply local ledger committed");
                gateway.completeCreatedScore(request);
                check(status(gateway,request).path("status").asText().equals("confirmed"),"creation confirms only after local completion");
                Customer c=customers.get(created.path("customer_id").asText());int before=c.posts;
                gateway.route("POST","/api/business/demo-customers",Map.of(),body);gateway.initializeCreatedScore(request);gateway.completeCreatedScore(request);
                check(c.posts==before,"duplicate create never writes initialization twice");
                ObjectNode snap=(ObjectNode)record.path("snapshot").deepCopy();snap.set("binding",record.path("result").path("ledger").path("binding"));snap.put("rule_version",RoundScoreContext.RULE_VERSION);
                snap.set("orders",JSON.createArrayNode());snap.put("now",Instant.now().plusSeconds(1000000).toString());
                JsonNode next=RoundScoreCalculator.calculate(record.path("result").path("ledger"),EMPTY,snap,"first-neutral-"+scene);
                check(next.path("initial_score").asInt()==expected&&next.path("current_round_score").asInt()==expected&&next.path("score_changes").isEmpty(),"neutral first message continues existing ledger despite changed order/time");
                check(next.path("ledger").path("rounds").size()==1,"one neutral message adds one dialogue round");
                ObjectNode altered=body.deepCopy();altered.put("username","other name");
                try{gateway.route("POST","/api/business/demo-customers",Map.of(),altered);throw new AssertionError("changed request accepted");}catch(BusinessGateway.GatewayException e){check(e.status==409,"changed body rejected");}
            }
            String lost="failed-write";JsonNode created=gateway.route("POST","/api/business/demo-customers",Map.of(),createBody(lost,"inside"));Customer c=customers.get(created.path("customer_id").asText());
            rejectPost.set(true);
            try{gateway.initializeCreatedScore(lost);throw new AssertionError("failed save accepted");}catch(BusinessGateway.GatewayException expected){}
            check(status(gateway,lost).path("status").asText().equals("pending"),"write failure must stay pending");
            JsonNode frozen=c.lastPayload.deepCopy();c.profile.set("orders",JSON.createArrayNode());rejectPost.set(false);
            BusinessGateway recovered=new BusinessGateway(auth,"fixture-token",receipts);
            JsonNode saved=recovered.initializeCreatedScore(lost);
            check(c.lastPayload.equals(frozen)&&saved.path("result").path("initial_score").asInt()==61,"restart retries frozen payload without recomputing orders");recovered.completeCreatedScore(lost);
            String readFailure="failed-readback";created=recovered.route("POST","/api/business/demo-customers",Map.of(),createBody(readFailure,"new"));c=customers.get(created.path("customer_id").asText());rejectReadback.set(true);
            try{recovered.initializeCreatedScore(readFailure);throw new AssertionError("failed readback accepted");}catch(BusinessGateway.GatewayException expected){}
            check(status(recovered,readFailure).path("status").asText().equals("pending"),"readback failure must stay pending");int posts=c.posts;rejectReadback.set(false);
            recovered.initializeCreatedScore(readFailure);check(c.posts==posts,"persisted upstream receipt recovers by GET without resubmitting");recovered.completeCreatedScore(readFailure);
            HarnessServer.ReplyRunner noModel=(a,b,d,p)->{models.incrementAndGet();throw new AssertionError("initialization called a dialogue model");};
            HarnessServer app=new HarnessServer(recovered,temp.resolve("harness.json"),noModel,noModel,noModel,null,noModel,input->{models.incrementAndGet();throw new AssertionError("initialization called score model");});
            var listenersField=HarnessServer.class.getDeclaredField("listeners");listenersField.setAccessible(true);
            @SuppressWarnings("unchecked") var listeners=(java.util.List<java.util.concurrent.BlockingQueue<String>>)listenersField.get(app);
            var activities=new java.util.concurrent.LinkedBlockingQueue<String>();listeners.add(activities);
            var createLocal=HarnessServer.class.getDeclaredMethod("createCustomer",JsonNode.class);createLocal.setAccessible(true);
            JsonNode localBody=obj("request_id","local-created-event","username","local event fixture");
            createLocal.invoke(app,localBody);createLocal.invoke(app,localBody);
            check(activities.stream().filter(event->event.contains("\"kind\":\"created\"")).count()==1,"local creation publishes once and duplicate request stays quiet");
            activities.clear();
            app.dispatch("POST","/api/business/demo-customers",Map.of(),createBody("harness-create","inside"));
            app.dispatch("POST","/api/business/demo-customers",Map.of(),createBody("harness-create","inside"));
            check(activities.stream().filter(event->event.contains("\"kind\":\"created\"")).count()==1,"confirmed business creation publishes once across receipt retries");
            check(status(recovered,"harness-create").path("status").asText().equals("confirmed"),"Harness orchestration completes initialization");
            JsonNode local=HarnessStateStore.read(temp.resolve("harness.json"));check(local.toString().contains("initial_score"),"Harness persists local initial ledger");
            check(models.get()==0&&unexpected.get()==0,"only upstream facts and deterministic calculation are used");
            app.shutdown();
            System.out.println("CreateScoreInitializationContractCheck passed: 0/61/41 before messages, neutral continuation, null defaults, durable pending/completion, duplicate/body guards, restart frozen payload, readback recovery, local Harness ledger, and zero model calls.");
        } finally {
            stub.stop(0);
            try(var files=Files.walk(temp)){for(Path path:files.sorted(java.util.Comparator.reverseOrder()).toList())Files.deleteIfExists(path);}
        }
    }
    private static JsonNode status(BusinessGateway gateway,String request){return gateway.route("GET","/api/business/demo-customers/creation-status",Map.of("request_id",request),null);}
    private static ObjectNode createBody(String request,String scene){
        ObjectNode body=obj("request_id",request,"username","fixture "+scene,"scenario",scene.equals("new")?"new":"repurchase");
        if(scene.equals("new"))body.put("repurchase_target_id","T").put("product_id","P");
        if(!scene.equals("new"))body.set("target_product",obj("product_id","P","name","fixture product","specification","1 unit"));
        return body;
    }
}
