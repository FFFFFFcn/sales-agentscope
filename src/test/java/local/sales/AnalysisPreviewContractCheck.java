package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** Pending results are isolated from business facts and never imply successful persistence. */
public final class AnalysisPreviewContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception {
        ObjectNode c=(ObjectNode)JSON.readTree("""
                {"customer_id":"c1","conversation_id":"v1","customer_profile_id":"p1","enterprise_id":"e1",
                 "account_id":"a1","control_version":2,"business_control_version":3,"last_message_seq":8,"last_job":"r1",
                 "jobs":{"r1":{"request_id":"r1","phase":"processing","through_seq":8,"analysis_persistence_status":"pending","analysis_ready_at":"2026-10-16T00:00:00Z",
                 "analysis_binding":{"customer_id":"c1","conversation_id":"v1","profile_id":"p1","enterprise_id":"e1",
                 "account_id":"a1","control_version":2,"business_control_version":3,"through_message_seq":8,"request_id":"r1"},
                 "analysis_preview_fields":{"concern":[],"intent":"询价","purchase_intent_score":20}}}}
                """);
        var preview=HarnessServer.analysisPreview(c);
        check(preview.isObject(),"pending real results available before reply payload");
        check(preview.path("persistence_status").asText().equals("pending"),"pending never saved");
        check(!preview.path("analysis").has("profile"),"no business fact replacement");
        for(String field:new String[]{"conversation_id","customer_profile_id","enterprise_id","account_id"}) {
            ObjectNode changed=c.deepCopy();changed.put(field,"other");
            check(HarnessServer.analysisPreview(changed).isNull(),field+" invalidation");
        }
        ObjectNode newer=c.deepCopy();newer.put("last_message_seq",9);
        check(HarnessServer.analysisPreview(newer).isNull(),"new message invalidation");
        ObjectNode task=(ObjectNode)newer.path("jobs").path("r1");task.putObject("sync_receipt").put("seq",9);
        check(HarnessServer.analysisPreview(newer).isObject(),"original result survives its own saved reply");
        task.put("phase","cancelled");check(HarnessServer.analysisPreview(newer).isNull(),"cancel invalidation");
        task=(ObjectNode)c.path("jobs").path("r1");task.put("analysis_persistence_status","failed").put("analysis_error","upstream_timeout");
        check(HarnessServer.analysisPreview(c).path("persistence_status").asText().equals("failed"),"failed result retained with failure status");
        c.put("last_job","r2");check(HarnessServer.analysisPreview(c).isNull(),"new request invalidates old cache");
        c.put("last_job","r1");
        var upstream=com.sun.net.httpserver.HttpServer.create(new java.net.InetSocketAddress("127.0.0.1",0),0);
        upstream.createContext("/employee/me",exchange->{
            byte[] bytes="{\"code\":200,\"data\":{\"user_id\":\"a1\",\"enterprise_id\":\"e1\"}}".getBytes();
            exchange.sendResponseHeaders(200,bytes.length);exchange.getResponseBody().write(bytes);exchange.close();
        });upstream.start();
        HarnessServer harness=null;
        try {
            var temp=java.nio.file.Files.createTempDirectory("preview-isolation-");
            String base="http://127.0.0.1:"+upstream.getAddress().getPort();
            var auth=temp.resolve("auth.json");java.nio.file.Files.writeString(auth,"{\"base_url\":\""+base+"\"}");
            var gateway=new BusinessGateway(auth,"fixture",temp.resolve("receipts.json"));
            var identity=gateway.route("GET","/api/business/identity",java.util.Map.of(),JSON.createObjectNode());
            String rawScope=identity.path("connection_id").asText()+"|e1|a1|c1|v1";
            String scope=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(rawScope.getBytes()));
            c.put("scope",scope);
            harness=new HarnessServer(gateway,temp.resolve("store.json"),(a,b,d,e)->"unused");
            var stateField=HarnessServer.class.getDeclaredField("state");stateField.setAccessible(true);
            ((ObjectNode)stateField.get(harness)).withObject("business_customers").set(scope,c);
            var persist=HarnessServer.class.getDeclaredMethod("persist");persist.setAccessible(true);persist.invoke(harness);
            var lockField=HarnessServer.class.getDeclaredField("lock");lockField.setAccessible(true);
            var journalField=HarnessServer.class.getDeclaredField("eventJournal");journalField.setAccessible(true);
            EventJournal journal=(EventJournal)journalField.get(harness);
            var listenersField=HarnessServer.class.getDeclaredField("listeners");listenersField.setAccessible(true);
            @SuppressWarnings("unchecked") var subscribers=(java.util.List<java.util.concurrent.BlockingQueue<String>>)listenersField.get(harness);
            var notifications=new java.util.concurrent.LinkedBlockingQueue<String>();subscribers.add(notifications);
            journal.host("business-"+scope,"v1","r1","REQUEST_ACCEPTED",JSON.createObjectNode().put("through_seq",8));
            Object lock=lockField.get(harness);
            var entered=new java.util.concurrent.CountDownLatch(1);var release=new java.util.concurrent.CountDownLatch(1);
            Thread blocked=new Thread(()->{synchronized(lock){synchronized(gateway){entered.countDown();try{release.await();}catch(InterruptedException ignored){}}}});
            blocked.start();entered.await();
            long started=System.nanoTime();
            try {
                var result=harness.dispatch("GET","/api/business/customers/c1/analysis-preview",java.util.Map.of("conversation_id","v1"),JSON.createObjectNode());
                check(result.path("cache_status").asText().equals("hit"),"isolated account cache hit");
                check(result.path("preview").path("binding").path("request_id").asText().equals("r1"),"original request preserved");
                long elapsed=(System.nanoTime()-started)/1_000_000;
                check(elapsed<250,"fast endpoint blocked by save/global monitor: "+elapsed);
                System.out.println("AnalysisPreviewContractCheck: monitor-blocked fast read "+elapsed+" ms");
                journal.host("business-"+scope,"v1","r1","RUN_STARTED",JSON.createObjectNode());
                check(notifications.stream().anyMatch(value->value.contains("event_log")),"journal notifies live SSE subscribers without taking the state monitor");
                var live=harness.dispatch("GET","/api/business/customers/c1/analysis-preview",java.util.Map.of("conversation_id","v1"),JSON.createObjectNode());
                check(live.path("runtime").path("runtime_steps").path(1).path("status").asText().equals("running"),"new lifecycle event visible before state/save monitor releases");
                var log=harness.dispatch("GET","/api/business/customers/c1/events",java.util.Map.of("conversation_id","v1","request_id","r1"),JSON.createObjectNode());
                check(log.path("items").size()==2,"event read never waits for full analysis/save");
                check(log.path("items").path(1).path("type").asText().equals("RUN_STARTED"),"event identity and real time retained");
                check(harness.dispatch("GET","/api/business/customers/c1/analysis-preview",java.util.Map.of("conversation_id","other"),JSON.createObjectNode()).path("preview").isNull(),"conversation cache miss");
            } finally {release.countDown();blocked.join();}
        } finally {if(harness!=null)harness.shutdown();upstream.stop(0);}
        System.out.println("AnalysisPreviewContractCheck: 16 checks passed");
    }
}
