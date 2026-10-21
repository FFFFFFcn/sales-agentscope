package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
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

/** Local upstream fixtures; no external customer is mutated by this check. */
public final class BusinessGatewayContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static JsonNode parse(String value) throws Exception { return JSON.readTree(value); }
    private static void check(boolean good, String message) { if(!good)throw new AssertionError(message); }
    private static void fails(Runnable action,int status,String message) {
        try { action.run();throw new AssertionError(message); }
        catch(BusinessGateway.GatewayException expected){check(expected.status==status,message);}
    }
    public static void main(String[] args) throws Exception {
        if(args.length>0&&args[0].equals("--live")) { live(); return; }
        AtomicInteger logins=new AtomicInteger(), creates=new AtomicInteger(), syncs=new AtomicInteger();
        AtomicBoolean denied=new AtomicBoolean(), rejectAll=new AtomicBoolean();
        AtomicReference<String> rejectedBearer=new AtomicReference<>("");
        Map<String,AtomicInteger> counts=new ConcurrentHashMap<>();
        AtomicReference<String> failedWaveBearer=new AtomicReference<>("");
        var waveArrived=new java.util.concurrent.CountDownLatch(8);var waveRetryFailed=new java.util.concurrent.CountDownLatch(1);
        AtomicInteger waveOldResponses=new AtomicInteger();
        HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        var stubWorkers=java.util.concurrent.Executors.newCachedThreadPool();stub.setExecutor(stubWorkers);
        String employee="{\"user_id\":\"2\",\"enterprise_id\":\"5\",\"name\":\"fixture employee\"}";
        String target="{\"repurchase_target_id\":\"T\",\"name\":\"fixture target\",\"products\":[{\"product_id\":\"P\",\"name\":\"fixture product\",\"specification\":\"1 unit\"}],\"core_product_id\":\"P\",\"cycle_product_id\":\"P\",\"version_no\":1}";
        String customer="{\"customer_id\":\"1\",\"enterprise_id\":\"5\",\"conversation_id\":\"10\",\"current_profile_id\":\"20\",\"current_repurchase_target_id\":\"T\",\"is_demo\":true,\"created_at\":\"2026-10-01T00:00:00Z\",\"diseases\":[\"business disease\"],\"display_diseases\":[\"target disease\",\"business disease\"],\"target_diseases\":[\"target disease\"]}";
        String profile="{\"profile_id\":\"20\",\"customer_id\":\"1\",\"enterprise_id\":\"5\",\"version_no\":3,\"repurchase_target_id\":\"T\",\"target_snapshot\":"+target+",\"ended_at\":null,\"analyzed_through_message_key\":\"m1\",\"orders\":[]}";
        String dynamics="{\"profile_id\":\"20\",\"analysis_status\":\"READY\",\"repurchase_target\":{\"products\":[{\"product_id\":\"P\",\"name\":\"fixture product\",\"specification\":\"1 unit\"}],\"product_count\":1},\"sync_context\":{\"profile_id\":\"20\",\"profile_version\":3,\"analysis_revision\":2,\"conversation_id\":\"10\",\"control_version\":1,\"through_message_key\":\"m2\"}}";
        AtomicReference<String> currentCustomer=new AtomicReference<>(customer),currentProfile=new AtomicReference<>(profile),writeFailure=new AtomicReference<>("");
        Map<String,JsonNode> writes=new ConcurrentHashMap<>();AtomicReference<String> deleteQuery=new AtomicReference<>("");
        stub.createContext("/",exchange -> {
            String path=exchange.getRequestURI().getPath(), result=null; int status=200;
            try {
                String method=exchange.getRequestMethod();counts.computeIfAbsent(method+" "+path,ignored->new AtomicInteger()).incrementAndGet();byte[] requestBytes=exchange.getRequestBody().readAllBytes();
                JsonNode payload=requestBytes.length==0?JSON.createObjectNode():JSON.readTree(requestBytes);
                if(!method.equals("GET"))writes.put(method+" "+path,payload);
                if(path.equals("/auth/login")) {
                    logins.incrementAndGet();
                    result="{\"access_token\":\"fixture-token-"+logins.get()+"\",\"token_type\":\"bearer\",\"expires_in\":28800,\"employee\":"+employee+"}";
                } else if(path.equals("/enterprise/current")&&!failedWaveBearer.get().isEmpty()) {
                    String bearer=exchange.getRequestHeaders().getFirst("Authorization");
                    if(failedWaveBearer.get().equals(bearer)) {
                        waveArrived.countDown();
                        try {
                            if(!waveArrived.await(5,java.util.concurrent.TimeUnit.SECONDS))throw new AssertionError("old token wave did not arrive");
                            if(waveOldResponses.getAndIncrement()!=0&&!waveRetryFailed.await(5,java.util.concurrent.TimeUnit.SECONDS))throw new AssertionError("refresh retry did not fail");
                        } catch(InterruptedException e){Thread.currentThread().interrupt();throw new RuntimeException(e);}
                    } else waveRetryFailed.countDown();
                    status=401;
                } else if(rejectAll.get()||(!rejectedBearer.get().isEmpty()&&rejectedBearer.get().equals(exchange.getRequestHeaders().getFirst("Authorization"))))status=401;
                else if(path.equals("/enterprise/current")&&!denied.getAndSet(true))status=401;
                else if(path.equals("/employee/me"))result=employee;
                else if(path.equals("/enterprise/current"))result="{\"enterprise_id\":\"5\",\"name\":\"fixture enterprise\"}";
                else if(path.equals("/customer/1")) {
                    if(method.equals("PATCH")) {
                        var next=(com.fasterxml.jackson.databind.node.ObjectNode)JSON.readTree(currentCustomer.get());
                        if(payload.has("diseases")&&!writeFailure.get().equals("disease")) {
                            next.set("diseases",payload.get("diseases"));var display=JSON.createArrayNode().add("target disease");payload.path("diseases").forEach(display::add);next.set("display_diseases",display);currentCustomer.set(next.toString());
                        }
                        if(payload.has("repurchase_target_id")&&!writeFailure.get().equals("target")) {
                            next.set("current_repurchase_target_id",payload.get("repurchase_target_id"));currentCustomer.set(next.toString());
                            currentProfile.set(profile.replace("\"repurchase_target_id\":\"T\"","\"repurchase_target_id\":\"U\""));
                        }
                    }
                    result=currentCustomer.get();
                }
                else if(path.equals("/customer/2"))result=customer.replace("\"customer_id\":\"1\"","\"customer_id\":\"2\"").replace("\"is_demo\":true","\"is_demo\":false");
                else if(path.equals("/customer-profile/20"))result=currentProfile.get();
                else if(path.equals("/customer/1/realtime-dynamics"))result=dynamics;
                else if(path.equals("/conversation"))result="{\"items\":[{\"conversation_id\":\"10\",\"customer\":{\"customer_id\":\"1\",\"display_name\":\"fixture customer\"},\"current_profile\":{\"stage_code\":\"LV1\"},\"reception_mode\":\"AUTO\",\"unread_count\":1}],\"total\":1}";
                else if(path.equals("/conversation/10"))result="{\"conversation_id\":\"10\",\"customer\":{\"customer_id\":\"1\"},\"reception_mode\":\"AUTO\",\"control_version\":1,\"last_message_seq\":"+(syncs.get()>0?3:2)+"}";
                else if(path.equals("/conversation/messages/10")){
                    String third=syncs.get()>0?"{\"conversation_id\":\"10\",\"message_id\":\"103\",\"message_key\":\"customer-demo-message-id\",\"seq\":3,\"sender_type\":1,\"message_type\":1,\"customer_profile_id\":\"20\",\"content\":{\"text\":\"fixture message\"}},":"";
                    result="{\"items\":["+third+"{\"conversation_id\":\"10\",\"message_id\":\"102\",\"message_key\":\"m2\",\"seq\":2,\"sender_type\":3,\"message_type\":1,\"content\":{\"text\":\"upstream reply\"}},{\"conversation_id\":\"10\",\"message_id\":\"101\",\"message_key\":\"m1\",\"seq\":1,\"sender_type\":1,\"message_type\":1,\"content\":{\"text\":\"upstream question\"}}],\"has_more\":false,\"next_before_seq\":null}";
                }
                else if(path.equals("/knowledge-base")) {
                    if(method.equals("POST")) {var item=(com.fasterxml.jackson.databind.node.ObjectNode)payload.deepCopy();item.put("knowledge_id","K").put("owner_user_id","2").put("version_no",1);
                        if(writeFailure.get().equals("knowledge"))item.put("content","different content");result=item.toString();}
                    else result="{\"items\":[{\"knowledge_id\":\"K\",\"type\":1,\"title\":\"fixture script\",\"content\":\"fixture content\",\"enabled\":true}],\"total\":1}";
                }
                else if(path.equals("/knowledge-base/K")) {
                    if(method.equals("DELETE")){deleteQuery.set(exchange.getRequestURI().getRawQuery());result="{\"knowledge_id\":\"K\",\"deleted\":"+(!writeFailure.get().equals("delete"))+"}";}
                    else result="{\"knowledge_id\":\"K\",\"type\":1,\"visibility\":\"PERSONAL\",\"owner_user_id\":\"2\",\"version_no\":1}";
                }
                else if(path.equals("/conversation/reception/10")) {
                    if(payload.path("expected_control_version").asInt()!=1)status=409;
                    result="{\"reception_mode\":\"HUMAN\",\"control_version\":"+(writeFailure.get().equals("reception")?0:2)+",\"changed\":true}";
                }
                else if(path.equals("/repurchase-target/U"))result=target.replace("\"repurchase_target_id\":\"T\"","\"repurchase_target_id\":\"U\"");
                else if(path.equals("/demo/customers")){creates.incrementAndGet();result="{\"customer_id\":\"3\",\"conversation_id\":\"30\",\"profile_id\":\"40\",\"created\":true}";}
                else if(path.equals("/conversation/message/sync")){syncs.incrementAndGet();result="{\"conversation_id\":\"10\",\"message_id\":\"103\",\"seq\":3,\"customer_profile_id\":\"20\",\"created\":true}";}
                else status=404;
                byte[] bytes=("{\"code\":"+(status==200?200:status)+",\"data\":"+(result==null?"null":result)+"}").getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
            } finally {exchange.close();}
        });
        stub.start();Path temp=Files.createTempDirectory("business-gateway-check-");
        Path auth=temp.resolve("auth.json"),receipts=temp.resolve("receipts.json");
        Files.writeString(auth,"{\"base_url\":\"http://127.0.0.1:"+stub.getAddress().getPort()+"\",\"account_name\":\"fixture\",\"password\":\"fixture\",\"expected_user_id\":\"2\",\"expected_enterprise_id\":\"5\"}");
        try {
            BusinessGateway gateway=new BusinessGateway(auth,null,receipts);
            JsonNode identity=gateway.route("GET","/api/business/identity",Map.of(),null);
            check(identity.path("user_id").asText().equals("2")&&logins.get()==1,"login employee is reused without an identity query");
            for(int i=0;i<10;i++)gateway.route("GET","/business/identity",Map.of(),null);
            check(!counts.containsKey("GET /employee/me")&&logins.get()==1,"valid login identity and token must be reused");
            var expiryField=BusinessGateway.class.getDeclaredField("tokenExpiry");expiryField.setAccessible(true);
            long remaining=java.time.Duration.between(java.time.Instant.now(),(java.time.Instant)expiryField.get(gateway)).getSeconds();
            check(remaining>=28765&&remaining<=28770,"eight hour expiry retains the existing thirty second margin");
            gateway.route("GET","/organization",Map.of(),null);check(logins.get()==2,"401 must refresh exactly once");
            expiryField.set(gateway,java.time.Instant.EPOCH);gateway.route("GET","/business/identity",Map.of(),null);
            check(logins.get()==3,"expired token refreshes before reusing its employee");
            var tokenField=BusinessGateway.class.getDeclaredField("token");tokenField.setAccessible(true);
            rejectedBearer.set("Bearer "+tokenField.get(gateway));int concurrentBefore=logins.get();
            try(var pool=java.util.concurrent.Executors.newFixedThreadPool(8)) {
                var futures=new java.util.ArrayList<java.util.concurrent.Future<?>>();
                for(int i=0;i<8;i++)futures.add(pool.submit(()->gateway.route("GET","/organization",Map.of(),null)));
                for(var f:futures)f.get();
            }
            rejectedBearer.set("");check(logins.get()==concurrentBefore+1,"concurrent rejected token refreshes only once");
            BusinessGateway staticGateway=new BusinessGateway(auth,"fixture-static",temp.resolve("static-receipts.json"));
            try(var pool=java.util.concurrent.Executors.newFixedThreadPool(8)) {
                var futures=new java.util.ArrayList<java.util.concurrent.Future<?>>();
                for(int i=0;i<8;i++)futures.add(pool.submit(()->staticGateway.route("GET","/business/identity",Map.of(),null)));
                for(var f:futures)f.get();
            }
            check(counts.get("GET /employee/me").get()==1,"static token identity is verified once across concurrent calls");
            Map<String,Integer> batchBefore=new java.util.HashMap<>();counts.forEach((k,v)->batchBefore.put(k,v.get()));
            try(var batch=gateway.readBatch()) {
                gateway.route("GET","/business/customers/1/conversation",Map.of(),null);
                gateway.route("GET","/business/customers/1/messages",Map.of(),null);
                JsonNode newest=gateway.route("GET","/business/customers/1/messages",Map.of("limit","1"),null);
                check(newest.path("items").size()==1&&newest.path("items").get(0).path("seq").asInt()==2
                        &&newest.path("has_more").asBoolean()&&newest.path("next_before_seq").asInt()==2,"binding-sized reads reuse the larger page with a valid older-message cursor");
                gateway.route("GET","/business/customers/1/panel",Map.of(),null);
                gateway.route("GET","/business/customers/1/analysis/status",Map.of(),null);
            }
            for(String key:java.util.List.of("GET /customer/1","GET /conversation/10","GET /conversation/messages/10","GET /customer-profile/20","GET /customer/1/realtime-dynamics"))
                check(counts.get(key).get()-batchBefore.getOrDefault(key,0)==1,"one GET per snapshot batch: "+key);
            int customerReads=counts.get("GET /customer/1").get();gateway.route("GET","/business/customers/1/conversation",Map.of(),null);
            check(counts.get("GET /customer/1").get()==customerReads+1,"snapshot cache never leaks into later requests");
            int beforeCreationReads=counts.get("GET /customer/1").get();
            try(var pool=java.util.concurrent.Executors.newFixedThreadPool(8)) {
                var futures=new java.util.ArrayList<java.util.concurrent.Future<?>>();
                for(int i=0;i<8;i++)futures.add(pool.submit(()->gateway.route("GET","/business/customers",Map.of(),null)));
                for(var f:futures)f.get();
            }
            check(counts.get("GET /customer/1").get()==beforeCreationReads+1,"concurrent directories share immutable creation-time read");
            JsonNode directory=gateway.route("GET","/business/customers",Map.of(),null);
            check(directory.path("total").asInt()==1&&directory.path("customers").get(0).hasNonNull("created_at"),"business directory projection");
            JsonNode panel=gateway.route("GET","/business/customers/1/workbench-read",Map.of(),null);
            check(panel.path("customer").path("display_diseases").size()==2,"upstream disease projection must survive");
            check(panel.path("dynamics").path("analysis_revision").asInt()==2,"nested analysis revision");
            JsonNode messages=gateway.route("GET","/business/customers/1/messages",Map.of(),null);
            check(messages.path("items").get(0).path("seq").asInt()==1&&messages.path("is_demo").asBoolean(),"message ordering and demo scope");
            JsonNode status=gateway.route("GET","/business/customers/1/analysis/status",Map.of(),null);
            check(status.path("analyzed_through_seq").asInt()==1,"committed boundary must not copy latest sync context");
            check(status.path("pending").isNull()&&status.path("execution_owner").asText().equals("upstream"),"do not manufacture pending jobs");
            check(gateway.route("GET","/business/customers/harness-local/messages",Map.of(),null)==null,"local harness must remain independent");
            check(gateway.route("GET","/business/knowledge",Map.of("type","1"),null).path("items").size()==1,"knowledge projection");
            JsonNode createBody=parse("{\"request_id\":\"fixture-create\",\"username\":\"fixture demo\"}");
            JsonNode created=gateway.route("POST","/business/demo-customers",Map.of(),createBody);
            check(created.path("conversation_id").asText().equals("30"),"create fixed conversation receipt");
            gateway.route("POST","/business/demo-customers",Map.of(),createBody);check(creates.get()==1,"creation must preserve idempotent receipt");
            BusinessGateway recovered=new BusinessGateway(auth,null,receipts);
            check(recovered.route("GET","/business/demo-customers/creation-status",Map.of("request_id","fixture-create"),null).path("status").asText().equals("pending"),"creation receipt survives restart but initialization is not confirmed");
            try{gateway.route("POST","/business/customers/2/demo-customer-messages",Map.of(),parse("{\"client_message_id\":\"forbidden\",\"text\":\"must not send\",\"conversation_id\":\"10\"}"));throw new AssertionError("real customer write allowed");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==403,"real customer simulation must be forbidden");}
            JsonNode inbound=parse("{\"client_message_id\":\"message-id\",\"text\":\"fixture message\",\"conversation_id\":\"10\"}");
            gateway.route("POST","/business/customers/1/demo-customer-messages",Map.of(),inbound);
            gateway.route("POST","/business/customers/1/demo-customer-messages",Map.of(),inbound);
            check(syncs.get()==1,"message idempotency receipt");
            JsonNode script=parse("{\"title\":\" new title \",\"content\":\" new content \"}");
            JsonNode scriptResult=gateway.route("POST","/business/knowledge",Map.of(),script);
            check(scriptResult.path("item").path("content").asText().equals("new content"),"personal script receipt contains normalized content");
            JsonNode scriptPayload=writes.get("POST /knowledge-base");
            check(scriptPayload.path("type").asInt()==1&&scriptPayload.path("visibility").asText().equals("PERSONAL")&&scriptPayload.path("media_type").asInt()==1&&scriptPayload.path("enabled").asBoolean(),"personal script payload must use correct type and visibility");
            writeFailure.set("knowledge");fails(()->gateway.route("POST","/business/knowledge",Map.of(),script),502,"mismatched original script receipt must not be success");writeFailure.set("");
            gateway.route("DELETE","/business/knowledge/K",Map.of("version_no","1"),null);
            check(java.util.Arrays.stream(deleteQuery.get().split("&")).filter(v->!v.isEmpty()).toList().equals(java.util.List.of("version_no=1")),"script delete transmits exact optimistic-lock version");
            fails(()->gateway.route("DELETE","/business/knowledge/K",Map.of("version_no","2"),null),409,"stale script delete must stop before mutation");
            writeFailure.set("delete");fails(()->gateway.route("DELETE","/business/knowledge/K",Map.of("version_no","1"),null),502,"unconfirmed delete receipt must not be success");writeFailure.set("");
            JsonNode reception=parse("{\"reception_mode\":\"HUMAN\",\"expected_control_version\":1,\"reason\":\"fixture takeover\"}");
            JsonNode changed=gateway.route("PATCH","/business/customers/1/reception",Map.of(),reception);
            check(changed.path("control_version").asInt()==2&&writes.get("PATCH /conversation/reception/10").equals(reception),"PATCH reception must forward exact CAS and reason");
            JsonNode staleReception=parse("{\"reception_mode\":\"HUMAN\",\"expected_control_version\":9,\"reason\":\"fixture takeover\"}");
            fails(()->gateway.route("PATCH","/business/customers/1/reception",Map.of(),staleReception),409,"upstream reception CAS conflict must propagate");
            writeFailure.set("reception");fails(()->gateway.route("PATCH","/business/customers/1/reception",Map.of(),reception),502,"regressing reception version must not be success");writeFailure.set("");
            JsonNode disease=parse("{\"name\":\"added disease\"}");JsonNode diseaseResult;
            try(var batch=gateway.readBatch()) {
                gateway.route("GET","/business/customers/1/panel",Map.of(),null);
                int preMutationReads=counts.get("GET /customer/1").get();
                diseaseResult=gateway.route("POST","/business/customers/1/diseases",Map.of(),disease);
                check(counts.get("GET /customer/1").get()>preMutationReads,"write confirmation does an independent customer GET after mutation");
            }
            check(writes.get("PATCH /customer/1").path("diseases").size()==2&&diseaseResult.path("display_diseases").size()==3&&diseaseResult.path("target_diseases").get(0).asText().equals("target disease"),"disease append retains existing disease and target display then reads back");
            writeFailure.set("disease");JsonNode missingDisease=parse("{\"name\":\"unconfirmed disease\"}");fails(()->gateway.route("POST","/business/customers/1/diseases",Map.of(),missingDisease),502,"unconfirmed disease readback must not be success");writeFailure.set("");
            JsonNode newTarget=parse("{\"repurchase_target_id\":\"U\"}");writeFailure.set("target");fails(()->gateway.route("POST","/business/customers/1/target",Map.of(),newTarget),502,"unchanged target readback must not confirm new target");writeFailure.set("");
            JsonNode targetResult=gateway.route("POST","/business/customers/1/target",Map.of(),newTarget);
            check(writes.get("PATCH /customer/1").equals(newTarget)&&targetResult.path("target").path("repurchase_target_id").asText().equals("U"),"target patch must send only selected target and return coherent new profile snapshot");
            rejectedBearer.set("Bearer fixture-static");int beforeStaticReject=logins.get();
            fails(()->staticGateway.route("GET","/organization",Map.of(),null),401,"static token is never silently replaced with a login");
            rejectedBearer.set("");staticGateway.route("GET","/business/identity",Map.of(),null);
            check(counts.get("GET /employee/me").get()==2&&logins.get()==beforeStaticReject,"static token rejection invalidates only its identity");
            BusinessGateway failedWave=new BusinessGateway(auth,null,temp.resolve("failed-wave-receipts.json"));
            failedWave.route("GET","/business/identity",Map.of(),null);
            failedWaveBearer.set("Bearer "+tokenField.get(failedWave));int before=logins.get();
            try(var pool=java.util.concurrent.Executors.newFixedThreadPool(8)) {
                var futures=new java.util.ArrayList<java.util.concurrent.Future<?>>();
                for(int i=0;i<8;i++)futures.add(pool.submit(()->{
                    try{failedWave.route("GET","/organization",Map.of(),null);throw new AssertionError("second 401 hidden");}
                    catch(BusinessGateway.GatewayException expected){check(expected.status==401,"failed refresh status");}
                }));
                for(var f:futures)f.get(10,java.util.concurrent.TimeUnit.SECONDS);
            }
            check(logins.get()>=before+1,"late old-token 401 responses refresh instead of succeeding");
            for(int i=0;i<5;i++)fails(()->failedWave.route("GET","/organization",Map.of(),null),401,"failed refresh must not block the next attempt");
            check(logins.get()>=before+1+5,"each retry logs in again instead of waiting out a cooldown");
            failedWaveBearer.set("");
            System.out.println("BusinessGatewayContractCheck passed: authentication, identity, directory, panel, messages, analysis boundary, creation recovery, demo guard, idempotency, knowledge writes and delete versions, reception PATCH CAS, disease and target readback, and failure propagation.");
        } finally {stub.stop(0);stubWorkers.shutdownNow();Files.deleteIfExists(receipts);Files.deleteIfExists(auth);Files.deleteIfExists(temp);}
    }
    private static void live() throws Exception {
        BusinessGateway gateway=new BusinessGateway();long started=System.nanoTime();
        gateway.route("GET","/organization",Map.of(),null);
        gateway.route("GET","/business/identity",Map.of(),null);
        JsonNode directory=gateway.route("GET","/business/customers",Map.of("page_size","100"),null);
        String id=directory.path("customers").get(0).path("customer_id").asText();
        JsonNode panel=gateway.route("GET","/business/customers/"+id+"/workbench-read",Map.of(),null);
        JsonNode messages=gateway.route("GET","/business/customers/"+id+"/messages",Map.of(),null);
        JsonNode status=gateway.route("GET","/business/customers/"+id+"/analysis/status",Map.of(),null);
        gateway.route("GET","/business/knowledge",Map.of("type","1"),null);
        gateway.route("GET","/business/knowledge",Map.of("type","2"),null);
        System.out.println("Live business reads passed: total="+directory.path("total").asInt()+", panel_source="+panel.path("source_kind").asText()+", messages="+messages.path("items").size()+", analysis_owner="+status.path("execution_owner").asText()+", elapsed_ms="+((System.nanoTime()-started)/1_000_000));
    }
}
