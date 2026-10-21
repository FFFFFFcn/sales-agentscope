package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import static local.sales.BusinessHarnessContractCheck.*;

/** Real loopback HTTP PATCH/readback and persisted receipts; no business credentials or model calls. */
public final class BasicInfoBusinessContractCheck {
    private static ObjectNode extraction(String text,String request,int seq,ObjectNode fields) throws Exception {
        ObjectNode analysis=BasicInfoContext.validate(fields.toString(),text,request);
        analysis.set("binding",obj("customer_id","1","enterprise_id","5","account_id","2","profile_id","p1",
                "conversation_id","10","request_id",request,"through_message_seq",seq,"through_message_key","k"+seq,"business_control_version",1));
        return analysis;
    }
    private static ObjectNode empty() {return obj("address",null,"gender",null,"phone",null,"diseases",new JsonNode[0]);}
    public static void main(String[] args) throws Exception {
        var temp=Files.createTempDirectory("basic-info-business-");
        ObjectNode customer=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1",
                "name",null,"gender",null,"mobile",null,"diseases",new String[]{"高血压"},"target_diseases",new String[]{"关节炎"});
        ArrayNode messages=JSON.createArrayNode();AtomicInteger writes=new AtomicInteger(),reads=new AtomicInteger();
        AtomicReference<String> failure=new AtomicReference<>("");
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",exchange->{try {
            String path=exchange.getRequestURI().getPath(),method=exchange.getRequestMethod();
            JsonNode data=obj();int status=200;
            if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
            else if(path.equals("/customer/1")) {
                if(method.equals("PATCH")) {
                    ObjectNode patch=(ObjectNode)JSON.readTree(exchange.getRequestBody());writes.incrementAndGet();
                    patch.fieldNames().forEachRemaining(field->check(java.util.Set.of("name","gender","mobile","diseases").contains(field),"narrow PATCH fields"));
                    if(!failure.get().equals("readback"))customer.setAll(patch);
                    if(failure.get().equals("uncertain"))status=503;
                }else reads.incrementAndGet();
                data=customer.deepCopy();
            } else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","HUMAN",
                    "control_version",1,"last_message_seq",messages.size());
            else if(path.equals("/conversation/messages/10")) {
                ArrayNode reverse=JSON.createArrayNode();for(int i=messages.size()-1;i>=0;i--)reverse.add(messages.get(i));
                data=obj("items",reverse,"has_more",false);
            }else throw new AssertionError("Unexpected fixture route: "+path);
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
        }catch(Throwable e){e.printStackTrace();exchange.sendResponseHeaders(500,-1);}finally{exchange.close();}});
        server.start();Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
        try {
            String text="对了，我叫 马先生",request="name";add(messages,text);
            ObjectNode fields=empty();fields.set("address",obj("value","马先生","kind","preferred_address","status","asserted","evidence","我叫 马先生"));
            JsonNode receipt=gateway.saveBasicInfo("1","10",request,1,"p1",text,extraction(text,request,1,fields));
            check(receipt.path("persistence_status").asText().equals("saved")&&customer.path("name").asText().equals("马先生")
                    &&receipt.path("readback").path("name").asText().equals("马先生")&&reads.get()>=2,"name saved and independently read back");

            text="我是男的哦 手机13800138000";request="contact";add(messages,text);fields=empty();
            fields.set("gender",obj("value","male","status","asserted","evidence","我是男的"));
            fields.set("phone",obj("value","13800138000","status","asserted","evidence","手机13800138000"));
            ObjectNode contact=extraction(text,request,2,fields);
            gateway.saveBasicInfo("1","10",request,2,"p1",text,contact);
            check(customer.path("gender").asInt(-1)==1&&customer.path("mobile").asText().equals("13800138000")
                    &&customer.path("name").asText().equals("马先生"),"contact saved without clearing prior name");
            int before=writes.get();gateway.saveBasicInfo("1","10",request,2,"p1",text,contact);
            check(writes.get()==before,"same request never patches twice");
            customer.put("mobile","later-human-value");
            try{gateway.saveBasicInfo("1","10",request,2,"p1",text,contact);throw new AssertionError("duplicate overwrote human correction");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==409,"changed saved value is a conflict");}
            check(writes.get()==before&&customer.path("mobile").asText().equals("later-human-value"),"human correction retained");

            text="我有腰突的";request="disease";add(messages,text);fields=empty();
            fields.withArray("diseases").add(obj("value","腰突","assertion","self_reported","subject","self","status","asserted","evidence",text));
            ObjectNode disease=extraction(text,request,3,fields);gateway.saveBasicInfo("1","10",request,3,"p1",text,disease);
            check(customer.path("diseases").equals(JSON.readTree("[\"高血压\",\"腰突\"]")),"customer disease merged; target disease not copied");
            add(messages,"嗯嗯");before=writes.get();
            JsonNode noChanges=gateway.saveBasicInfo("1","10","empty",4,"p1","嗯嗯",extraction("嗯嗯","empty",4,empty()));
            check(noChanges.path("persistence_status").asText().equals("no_changes")&&writes.get()==before,"empty turn does not PATCH or clear data");
            try{gateway.saveBasicInfo("1","10","disease",3,"p1",text,disease);throw new AssertionError("stale request accepted");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==409,"newer customer message rejects old write");}
            check(writes.get()==before,"stale request performs no PATCH");

            text="叫我老马";request="readback-failure";add(messages,text);fields=empty();
            fields.set("address",obj("value","老马","kind","preferred_address","status","asserted","evidence",text));
            ObjectNode newName=extraction(text,request,5,fields);failure.set("readback");
            try{gateway.saveBasicInfo("1","10",request,5,"p1",text,newName);throw new AssertionError("false saved from HTTP 200");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==502,"unchanged readback is rejected");}
            failure.set("");gateway.saveBasicInfo("1","10",request,5,"p1",text,newName);
            check(customer.path("name").asText().equals("老马"),"original failed request recovers with actual readback");

            text="叫我马老师";request="uncertain";add(messages,text);fields=empty();
            fields.set("address",obj("value","马老师","kind","preferred_address","status","asserted","evidence",text));
            ObjectNode uncertain=extraction(text,request,6,fields);failure.set("uncertain");
            try{gateway.saveBasicInfo("1","10",request,6,"p1",text,uncertain);throw new AssertionError("uncertain save hidden");}
            catch(BusinessGateway.GatewayException expected){check(expected.status==503,"uncertain upstream result is retained");}
            before=writes.get();failure.set("");receipt=gateway.saveBasicInfo("1","10",request,6,"p1",text,uncertain);
            check(writes.get()==before&&receipt.path("persistence_status").asText().equals("saved"),"uncertain applied request recovers through readback without another PATCH");
            check(!Files.readString(temp.resolve("receipts.json")).contains("fixture-token"),"audit records exclude bearer token");
            System.out.println("PASS basic-info HTTP business writes: name/contact/disease, independent readback, empty turn, duplicate and human correction, stale fencing, failed and uncertain recovery.");
        }finally{server.stop(0);}
    }
    private static void add(ArrayNode messages,String text) {
        int seq=messages.size()+1;messages.add(obj("conversation_id","10","message_id","m"+seq,"message_key","k"+seq,
                "seq",seq,"sender_type",1,"message_type",1,"content",obj("text",text)));
    }
}
