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

/** Creation and binding recovery against an isolated upstream; no live credentials or model calls. */
public final class CustomerTargetCreationContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object... fields) {
        ObjectNode n=JSON.createObjectNode();for(int i=0;i<fields.length;i+=2)n.set((String)fields[i],JSON.valueToTree(fields[i+1]));return n;
    }
    private static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
    private static final class Fixture {
        String target="OLD",profile="old-profile",failure="";
        int posts,patches;
        JsonNode createdBody;
    }
    private static ObjectNode target(){return obj("repurchase_target_id","T","enabled",true,"products",new JsonNode[]{obj("product_id","P","name","product","specification","unit")});}
    private static ObjectNode body(String id){return obj("request_id",id,"username","fixture","scenario","new","repurchase_target_id","T","product_id","P");}
    private static JsonNode create(BusinessGateway g,JsonNode body){return g.route("POST","/api/business/demo-customers",Map.of(),body);}
    private static JsonNode status(BusinessGateway g,String id){return g.route("GET","/api/business/demo-customers/creation-status",Map.of("request_id",id),null);}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("customer-target-contract-");
        Map<String,Fixture> fixtures=new java.util.concurrent.ConcurrentHashMap<>();
        Map<String,String> ids=new java.util.concurrent.ConcurrentHashMap<>();AtomicInteger count=new AtomicInteger();
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{
            int code=200;JsonNode data=obj();
            try {
                String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
                byte[] bytes=ex.getRequestBody().readAllBytes();JsonNode input=bytes.length==0?obj():JSON.readTree(bytes);
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
                else if(path.equals("/repurchase-target/T"))data=target();
                else if(path.equals("/demo/customers")) {
                    String id=ids.computeIfAbsent(input.path("request_id").asText(),key->{String v=""+count.incrementAndGet();fixtures.put(v,new Fixture());return v;});
                    Fixture f=fixtures.get(id);f.posts++;f.createdBody=input;
                    data=obj("customer_id",id,"profile_id",f.profile,"conversation_id","c"+id,"created",true);
                } else if(path.startsWith("/customer-profile/")) {
                    String pid=path.substring("/customer-profile/".length());String id=pid.substring("profile-".length());Fixture f=fixtures.get(id);
                    data=obj("profile_id",pid,"customer_id",id,"enterprise_id","5","ended_at",null,
                        "repurchase_target_id",f.failure.equals("profile")?"WRONG":f.target,"target_snapshot",target());
                } else if(path.startsWith("/conversation/")) {
                    String cid=path.substring("/conversation/".length());data=obj("conversation_id",cid,"customer",obj("customer_id",cid.substring(1)),"control_version",1,"last_message_seq",0,"reception_mode","AUTO");
                } else if(path.startsWith("/customer/")) {
                    String id=path.substring("/customer/".length());Fixture f=fixtures.get(id);
                    if(method.equals("PATCH")) {
                        f.patches++;check(input.equals(obj("repurchase_target_id","T")),"only target ID is written upstream");
                        if(f.failure.equals("patch"))code=503;
                        else {f.target="T";f.profile="profile-"+id;if(f.failure.equals("lost"))code=503;}
                    }
                    if(method.equals("GET")&&f.failure.equals("readback")&&f.target.equals("T"))code=503;
                    data=obj("customer_id",id,"enterprise_id","5","conversation_id","c"+id,"current_repurchase_target_id",f.target,"current_profile_id",f.profile);
                } else code=404;
                byte[] out=obj("code",code,"data",data).toString().getBytes(StandardCharsets.UTF_8);ex.sendResponseHeaders(code,out.length);ex.getResponseBody().write(out);
            }catch(Throwable t){t.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}
        });server.start();
        Path auth=temp.resolve("auth.json");Files.writeString(auth,obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        try {
            for(String failure:new String[]{"","same","patch","lost","readback","profile"}) {
                String request="r-"+failure;Path receipts=temp.resolve("receipt-"+failure+".json");
                BusinessGateway gateway=new BusinessGateway(auth,"fixture",receipts);
                // Seed the upstream's original creation so every retry must resolve the same identity.
                String id=""+count.incrementAndGet();Fixture f=new Fixture();f.failure=failure;if(failure.equals("same")){f.target="T";f.profile="profile-"+id;}fixtures.put(id,f);ids.put(request,id);
                JsonNode first=null;
                try{first=create(gateway,body(request));check(failure.isEmpty()||failure.equals("same"),"binding/readback failure must fail creation completion");}
                catch(BusinessGateway.GatewayException e){check(!failure.isEmpty(),"unexpected binding failure: "+e.getMessage());}
                check(f.posts==1,"one upstream creation attempt");
                if(failure.equals("same"))check(f.patches==0,"already bound target does not rotate profile");
                if(first==null)try{gateway.initializeCreatedScore(request);throw new AssertionError("score initialized before binding");}catch(BusinessGateway.GatewayException expected){check(expected.getMessage().contains("目标绑定"),"score is gated by target readback");}
                check(!f.createdBody.has("target_product")&&!f.createdBody.has("repurchase_orders"),"first consultation never creates an order");
                check(!f.createdBody.has("repurchase_target_id")&&!f.createdBody.has("product_id"),"local selection is not sent as unsupported demo fields");
                check(status(gateway,request).path("status").asText().equals("pending"),"binding or score pending cannot report confirmed");
                int patches=f.patches;f.failure="";
                gateway=new BusinessGateway(auth,"fixture",receipts);
                JsonNode result=create(gateway,body(request));
                check(result.path("customer_id").asText().equals(id)&&result.path("profile_id").asText().equals("profile-"+id),"receipt uses original customer and newly bound profile");
                check(result.path("target_binding_status").asText().equals("saved")&&result.path("product_id").asText().equals("P"),"binding has verified receipt");
                check(f.posts==1,"restart recovery never creates again");
                check(f.patches==patches+(failure.equals("patch")?1:0),"lost write/readback does not repeat a successful patch");
                check(create(gateway,body(request)).equals(result)&&f.posts==1,"same body returns exact completed binding");
                ObjectNode altered=body(request);altered.put("product_id","different");
                try{create(gateway,altered);throw new AssertionError("changed pending body accepted");}catch(BusinessGateway.GatewayException e){check(e.status==409,"changed body is rejected");}
                JsonNode stored=JSON.readTree(Files.readString(receipts)).elements().next();
                check(stored.path("target_binding_readback").path("profile").path("profile_id").asText().equals("profile-"+id),"independent profile readback is persisted");
            }
            BusinessGateway g=new BusinessGateway(auth,"fixture",temp.resolve("invalid.json"));int before=count.get();
            ObjectNode invalid=body("invalid");invalid.put("product_id","missing");
            try{create(g,invalid);throw new AssertionError("invalid product accepted");}catch(BusinessGateway.GatewayException e){check(e.status==400&&"invalid".equals(e.validationRequestId),"invalid membership rejected with not-submitted identity");}
            invalid.remove("product_id");
            try{create(g,invalid);throw new AssertionError("missing product accepted");}catch(BusinessGateway.GatewayException e){check(e.status==400&&"invalid".equals(e.validationRequestId),"missing product rejected before submission");}
            check(count.get()==before,"invalid form creates no customer");
            System.out.println("CustomerTargetCreationContractCheck passed: target/profile readback, no orders, patch/lost-response/readback/profile recovery, original identity, restart, exact-body guards, and invalid-product rejection.");
        }finally{server.stop(0);try(var files=Files.walk(temp)){for(Path p:files.sorted(java.util.Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}}
    }
}
