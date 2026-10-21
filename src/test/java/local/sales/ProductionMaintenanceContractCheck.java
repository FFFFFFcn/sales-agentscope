package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** Real HTTP boundary and queued-work tests. Never calls an external service or model. */
public final class ProductionMaintenanceContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final HttpClient HTTP=HttpClient.newHttpClient();
    private static String base;
    private static void check(boolean value,String message) { if(!value)throw new AssertionError(message); }
    private static HttpResponse<String> call(String method,String path,String body,String token,String origin)throws Exception {
        var request=HttpRequest.newBuilder(URI.create(base+path)).timeout(Duration.ofSeconds(10));
        if(token!=null)request.header("Authorization","Bearer "+token);
        if(origin!=null)request.header("Origin",origin);
        if(body!=null)request.header("Content-Type","application/json");
        return HTTP.send(request.method(method,body==null?HttpRequest.BodyPublishers.noBody():HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());
    }
    public static void main(String[] args)throws Exception {
        Path dir=Files.createTempDirectory("production-maintenance-check-");
        var executor=Executors.newCachedThreadPool();
        String previous=System.getProperty("sales.maintenance.token");
        System.setProperty("sales.maintenance.token","fixture-maintenance-only");
        HarnessServer app=null;HttpServer server=null;
        CountDownLatch release=new CountDownLatch(1);
        try {
            MaintenanceControl fence=new MaintenanceControl(dir);
            var admitted=fence.enter();
            CountDownLatch attempted=new CountDownLatch(1);
            var enabling=executor.submit(()->{attempted.countDown();fence.setEnabled(true);return true;});
            attempted.await(2,TimeUnit.SECONDS);
            check(enabling.get(2,TimeUnit.SECONDS),"maintenance closes admission without waiting for a slow request");
            check(fence.activeRequests()==1,"already admitted request remains counted");
            admitted.close();check(fence.activeRequests()==0,"completed request releases active count");
            try { fence.enter();throw new AssertionError("new request admitted in maintenance"); } catch(MaintenanceControl.Unavailable expected) { }
            check(new MaintenanceControl(dir).enabled(),"maintenance survives restart");
            fence.setEnabled(false);
            Path auth=dir.resolve("auth.json"),store=dir.resolve("web-store.json");
            Files.writeString(auth,"{\"base_url\":\"http://127.0.0.1:1\"}");
            app=new HarnessServer(new BusinessGateway(auth,"",dir.resolve("receipts.json")),store,(a,b,c,d)->{throw new AssertionError("must not invoke model");});
            final HarnessServer subject=app;
            server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            server.setExecutor(executor);server.createContext("/api",subject::handle);server.start();
            base="http://127.0.0.1:"+server.getAddress().getPort();
            check(call("GET","/api/health",null,null,"http://127.0.0.1:5178").statusCode()==200,"development origin accepted");
            check(call("GET","/api/health",null,null,"https://ai-dev.xcjk.com").statusCode()==403,"different Origin rejected");
            check(call("GET","/api/maintenance",null,null,null).statusCode()==403,"control requires own token");
            check(call("POST","/api/maintenance","{\"enabled\":true,\"other\":1}","fixture-maintenance-only",null).statusCode()==400,"invalid control body rejected");
            var submit=HarnessServer.class.getDeclaredMethod("submitWork",String.class,Runnable.class);submit.setAccessible(true);
            CountDownLatch running=new CountDownLatch(1);
            submit.invoke(app,"fixture",(Runnable)()->{running.countDown();try{release.await();}catch(InterruptedException e){Thread.currentThread().interrupt();}});
            check(running.await(2,TimeUnit.SECONDS),"accepted work entered");
            var response=call("POST","/api/maintenance","{\"enabled\":true}","fixture-maintenance-only",null);
            check(response.statusCode()==200 && !JSON.readTree(response.body()).path("drained").asBoolean(),"queued/running work prevents drained status");
            check(call("POST","/api/business/demo-customers","{\"request_id\":\"must-not-create\",\"username\":\"fixture\"}",null,null).statusCode()==503,"creation blocked");
            check(call("POST","/api/business/customers/42/welcome","{}",null,null).statusCode()==503,"welcome recovery blocked");
            check(call("GET","/api/business/customers",null,null,null).statusCode()==503,"reads with possible state binding blocked before upstream");
            check(call("GET","/api/health",null,null,null).statusCode()==200,"health remains available");
            release.countDown();
            long until=System.nanoTime()+TimeUnit.SECONDS.toNanos(3);
            while(!app.maintenanceStatus().path("drained").asBoolean() && System.nanoTime()<until)Thread.sleep(10);
            check(app.maintenanceStatus().path("drained").asBoolean(),"work finished and admission remains closed");
            check(new MaintenanceControl(dir).enabled(),"HTTP maintenance persisted");
            check(!HarnessStateStore.read(store).toString().contains("must-not-create"),"blocked request not persisted");
            response=call("POST","/api/maintenance","{\"enabled\":false}","fixture-maintenance-only",null);
            check(response.statusCode()==200 && !JSON.readTree(response.body()).path("enabled").asBoolean(),"explicit resume");
            check(subject.dispatch("GET","/api/health",Map.of(),JSON.createObjectNode()).path("status").asText().equals("ok"),"normal dispatch restored");
            fence.quiesce();
            try { fence.setEnabled(false);throw new AssertionError("stopping fence reopened"); } catch(IllegalStateException expected) { }
            check(fence.enabled(),"stopping cannot be undone by a racing resume");
            var gateField=HarnessServer.class.getDeclaredField("maintenance");gateField.setAccessible(true);
            var busyPermit=((MaintenanceControl)gateField.get(subject)).enter();
            var stateLock=HarnessServer.class.getDeclaredField("lock");stateLock.setAccessible(true);
            synchronized(stateLock.get(subject)) {
                var shutdown=executor.submit(()->subject.gracefulShutdown(Duration.ofMillis(150)));
                shutdown.get(2,TimeUnit.SECONDS);
            }
            check(subject.maintenanceStatus().path("stopping").asBoolean(),"shutdown returns within timeout even with a busy request and held business lock");
            busyPermit.close();
            System.out.println("PASS production maintenance: admission race, durable fence, real HTTP auth/Origin, queued work, health, no upstream/model/state mutation for rejected requests, explicit resume");
        } finally {
            release.countDown();if(server!=null)server.stop(0);if(app!=null)app.shutdown();executor.shutdownNow();
            if(previous==null)System.clearProperty("sales.maintenance.token");else System.setProperty("sales.maintenance.token",previous);
        }
    }
}
