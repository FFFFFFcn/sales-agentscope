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
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Verifies configured source options and the exact value submitted to the business API. */
public final class CustomerSourceOptionsContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object... pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    private static void check(boolean ok,String label){if(!ok)throw new AssertionError(label);}
    private static JsonNode options(BusinessGateway g){return g.route("GET","/api/customer-create-options",Map.of(),null);}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("customer-sources-");AtomicInteger mutations=new AtomicInteger(),unexpected=new AtomicInteger();
        AtomicReference<JsonNode> created=new AtomicReference<>();
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{
            try {
                String path=ex.getRequestURI().getPath();JsonNode response;int status=200;
                if(!ex.getRequestMethod().equals("GET"))mutations.incrementAndGet();
                if(path.equals("/repurchase-target"))response=obj("code",200,"data",obj("items",new JsonNode[]{obj("repurchase_target_id","T","name","target","products",new JsonNode[]{obj("product_id","P","name","product","specification","unit")})},"total",1));
                else if(path.equals("/employee/me"))response=obj("code",200,"data",obj("user_id","2","enterprise_id","5"));
                else if(path.equals("/demo/customers")){created.set(JSON.readTree(ex.getRequestBody().readAllBytes()));response=obj("code",200,"data",obj("customer_id","1","conversation_id","10","created",true));}
                else {unexpected.incrementAndGet();status=404;response=obj("code",404,"data",null);}
                byte[] bytes=response.toString().getBytes(StandardCharsets.UTF_8);ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
            }finally{ex.close();}
        });server.start();
        Path auth=temp.resolve("auth.json");Files.writeString(auth,obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        try {
            BusinessGateway g=new BusinessGateway(auth,"fixture",temp.resolve("receipts.json"));
            JsonNode result=options(g);
            check(result.path("source_kind").asText().equals("configuration"),"source candidates are explicitly configured");
            check(result.path("sources").size()==1&&result.path("sources").get(0).equals(obj("value","短信","label","短信")),"configured SMS option is returned exactly");
            check(result.path("targets").size()==1,"target products still come from the business API");
            check(mutations.get()==0,"reading options performs no business writes");
            ObjectNode body=obj("request_id","sms-source","username","fixture","user_source","短信");
            JsonNode receipt=g.route("POST","/api/business/demo-customers",Map.of(),body);
            check(created.get().path("user_source").asText().equals("短信")&&receipt.path("user_source").asText().equals("短信"),"SMS source is submitted and receipted unchanged");
            g.route("POST","/api/business/demo-customers",Map.of(),body);
            check(mutations.get()==1,"repeating the same creation request retains its original receipt");
            check(unexpected.get()==0,"source options require no upstream source-list endpoint");
            System.out.println("CustomerSourceOptionsContractCheck passed: configured SMS option, business targets, exact submitted value, and idempotent receipt.");
        }finally{server.stop(0);try(var files=Files.walk(temp)){for(Path p:files.sorted(java.util.Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}}
    }
}
