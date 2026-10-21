package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** Isolated upstream fixture; exercises write/readback and the real event route without customer writes. */
public final class DiseaseOperationLogContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object... pairs) {ObjectNode node=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)node.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return node;}
    static void check(boolean value,String message) {if(!value)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("disease-operation-check-");
        HttpServer upstream=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        AtomicBoolean reject=new AtomicBoolean(),ignoreWrite=new AtomicBoolean();AtomicInteger writes=new AtomicInteger();
        ObjectNode customer=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
        upstream.createContext("/",exchange->{
            try {
                String path=exchange.getRequestURI().getPath();JsonNode data;int status=200;
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                else if(path.equals("/customer/1")) {
                    if(exchange.getRequestMethod().equals("PATCH")) {
                        writes.incrementAndGet();JsonNode body=JSON.readTree(exchange.getRequestBody());
                        if(reject.get())status=503;
                        else if(!ignoreWrite.get())customer.set("diseases",body.path("diseases"));
                    }
                    data=customer.deepCopy();
                } else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","HUMAN","control_version",1,"last_message_seq",0);
                else throw new AssertionError("unexpected fixture route "+path);
                byte[] bytes=obj("code",status==200?200:503,"data",data,"message","fixture write rejected").toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
            }catch(Throwable failure){failure.printStackTrace();exchange.sendResponseHeaders(500,-1);}finally{exchange.close();}
        });upstream.start();
        Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+upstream.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
        HarnessServer app=new HarnessServer(gateway,temp.resolve("store.json"),(a,b,c,d)->{throw new AssertionError("manual disease operation must not run an Agent");});
        String base="/api/business/customers/1/";
        try {
            JsonNode saved=app.dispatch("POST",base+"diseases",Map.of(),obj("name","测试疾病"));
            check(saved.path("disease").path("name").asText().equals("测试疾病")&&writes.get()==1,"preserve original save result");
            JsonNode success=app.dispatch("GET",base+"events",Map.of("conversation_id","10"),obj());
            check(success.path("items").size()==1&&success.path("items").get(0).path("type").asText().equals("DISEASE_SAVE_COMPLETED"),"success visible with no Agent job");
            check(success.path("items").get(0).path("payload").path("readback_confirmed").asBoolean(),"success follows readback");
            check(success.path("requests").size()==1&&success.path("request_id").asText().startsWith("disease-"),"default latest has operation identity");
            reject.set(true);
            try{app.dispatch("POST",base+"diseases",Map.of(),obj("name","失败测试"));throw new AssertionError("expected rejection");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==503,"preserve upstream exception");}
            JsonNode failed=app.dispatch("GET",base+"events",Map.of("conversation_id","10"),obj());
            JsonNode row=failed.path("items").get(0);
            check(failed.path("items").size()==1&&row.path("type").asText().equals("DISEASE_SAVE_FAILED"),"latest failure replaces earlier default selection");
            check(row.path("customer_id").asText().equals("1")&&row.path("conversation_id").asText().equals("10")
                    &&row.path("payload").path("account_id").asText().equals("2")&&row.path("payload").path("enterprise_id").asText().equals("5"),"scope and account identity");
            check(row.path("payload").path("http_status").asInt()==503&&row.path("payload").path("duration_ms").asDouble()>=0,"diagnostic status and duration");
            JsonNode exact=app.dispatch("GET",base+"events",Map.of("conversation_id","10","request_id",failed.path("request_id").asText()),obj());
            check(exact.path("items").equals(failed.path("items")),"explicit operation request remains readable");
            try{app.dispatch("GET",base+"events",Map.of("conversation_id","other"),obj());throw new AssertionError("wrong conversation accepted");}catch(RuntimeException expected){}
            reject.set(false);ignoreWrite.set(true);
            try{app.dispatch("POST",base+"diseases",Map.of(),obj("name","回读不一致"));throw new AssertionError("readback mismatch accepted");}
            catch(BusinessGateway.GatewayException expected){}
            JsonNode mismatch=app.dispatch("GET",base+"events",Map.of(),obj());
            check(mismatch.path("items").get(0).path("payload").path("error").asText().contains("回读未确认"),"readback failures retained in logs");
            JsonNode store=HarnessStateStore.read(temp.resolve("store.json"));
            for(JsonNode bound:store.path("business_customers"))check(bound.path("jobs").isEmpty()&&bound.path("last_job").isNull(),"manual operation creates no job");
            EventJournal journal=new EventJournal(temp.resolve("isolated-journal"),"fixture-secret");
            ObjectNode binding=obj("scope","account-a","customer_id","1","conversation_id","10","enterprise_id","5","account_id","2","last_job","existing-run");
            ObjectNode jobs=obj("existing-run",obj("request_id","existing-run","created_at","2026-10-16T00:00:00Z","phase","visible"));
            try{HarnessServer.recordDiseaseSave(journal,binding,()->{throw new BusinessGateway.GatewayException(502,"fixture-secret sk-abcdefghijk");});}catch(BusinessGateway.GatewayException expected){}
            JsonNode attached=journal.page("business-account-a","10","existing-run",0,200,jobs);
            check(attached.path("items").size()==1&&attached.path("requests").size()==1,"existing request receives operation without duplicate summary");
            check(!attached.toString().contains("fixture-secret")&&!attached.toString().contains("sk-abcdefghijk"),"diagnostic secrets redacted");
            check(journal.page("business-account-b","10","existing-run",0,200,jobs).path("items").isEmpty(),"account isolation");
            EventJournal reopened=new EventJournal(temp.resolve("isolated-journal"),"fixture-secret");
            check(reopened.hasDiseaseOperation("business-account-a","10","existing-run"),"journal restart retains operation");
            System.out.println("DiseaseOperationLogContractCheck: write/readback, latest/exact requests, diagnostics, scope, restart and no synthetic jobs passed");
        }finally{app.shutdown();upstream.stop(0);}
    }
}
