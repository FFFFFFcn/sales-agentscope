package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated HTTP contract: full current results, original bindings, CAS, receipts and readback. */
public final class FullSalesAnalysisContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object...p){ObjectNode n=JSON.createObjectNode();for(int i=0;i<p.length;i+=2)n.set((String)p[i],JSON.valueToTree(p[i+1]));return n;}
    static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
    static void rejected(Runnable work,String why){try{work.run();throw new AssertionError(why);}catch(BusinessGateway.GatewayException expected){}}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("full-analysis-check-");
        ObjectNode ctx=obj("profile_id","p1","profile_version",2,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key","mk1");
        ObjectNode dynamic=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED", "initial_stage",null,"current_stage",null,
                "current_round_score",9,"customer_states",new Object[]{obj("state","legacy","evidence","legacy")},
                "concern",null,"intent","legacy","ai_action_suggestion","legacy","recommended_script","legacy",
                "emotion_score",99,"purchase_intent_score",99,"predicted_repurchase_rate",0.7);
        ObjectNode product=obj("product_id","P","name","测试商品","specification","1瓶");
        ObjectNode target=obj("repurchase_target_id","T","products",new Object[]{product},"core_product_id","P","cycle_product_id","P","version_no",1);
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",2,"ended_at",null,"repurchase_target_id","T","target_snapshot",target,"orders",new Object[0]);
        dynamic.set("repurchase_target",target);dynamic.set("sync_context",ctx);
        var latest=new AtomicInteger(1);var control=new AtomicInteger(1);
        var history=JSON.createArrayNode();history.add(obj("conversation_id","10","message_id","m1","seq",1,"sender_type",1,"message_type",1,"content",obj("text","多少钱"),"customer_profile_id","p1"));
        AtomicInteger writes=new AtomicInteger(),rejectWrite=new AtomicInteger();AtomicReference<String> mismatch=new AtomicReference<>("");
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath();int status=200;JsonNode data=obj();
            if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
            else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
            else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
            else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode","HUMAN","control_version",control.get(),"last_message_seq",latest.get());
            else if(path.equals("/customer-profile/p1"))data=profile.deepCopy();
            else if(path.equals("/conversation/messages/10")) {
                int limit=50;long before=Long.MAX_VALUE;
                for(String part:ex.getRequestURI().getQuery().split("&")) {
                    String[] pair=part.split("=",2);
                    if(pair[0].equals("limit"))limit=Integer.parseInt(pair[1]);
                    if(pair[0].equals("before_seq"))before=Long.parseLong(pair[1]);
                }
                var reverse=JSON.createArrayNode();boolean more=false;
                for(int i=history.size()-1;i>=0;i--)if(history.get(i).path("seq").asLong()<before) {
                    if(reverse.size()==limit){more=true;break;}
                    reverse.add(history.get(i));
                }
                data=obj("items",reverse,"has_more",more,"next_before_seq",more?reverse.get(reverse.size()-1).path("seq"):null);
            }
            else if(path.equals("/customer/1/realtime-dynamics")){ObjectNode copy=dynamic.deepCopy();if(!mismatch.get().isEmpty())copy.put(mismatch.get(),"tampered");data=copy;}
            else if(path.equals("/customer/realtime-dynamics/1")) {
                JsonNode body=JSON.readTree(ex.getRequestBody());
                if(rejectWrite.get()!=0)status=rejectWrite.get();
                else if(!body.path("context").equals(ctx)){status=409;}else {
                    check(body.path("analysis").size()==10,"exact full fields");writes.incrementAndGet();
                    body.path("analysis").fields().forEachRemaining(e->{if(!e.getKey().equals("calibration_metadata"))dynamic.set(e.getKey(),e.getValue());});
                    for(String stage:new String[]{"initial_stage","current_stage"})dynamic.set(stage,body.path("stage_assessment").path(stage));
                    ctx.put("analysis_revision",1);dynamic.put("analysis_status","READY");
                    // Upstream may normalize decimal scores to integers.
                    dynamic.put("current_round_score",61);
                    data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",2,"analysis_revision",1);
                }
            }else status=404;
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable failure){failure.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}});server.start();
        try {
            String base="http://127.0.0.1:"+server.getAddress().getPort();
            Files.writeString(temp.resolve("auth.json"),obj("base_url",base).toString());
            ObjectNode store=obj();store.set(base+"|5|web-1-2|1|r1",obj("conversation_id","10","receipt",obj("seq",1),"body",obj("text","多少钱"),"payload",obj("message_key","mk1","customer_id","1","enterprise_id","5","sender_type",1,"message_type",1,"customer_profile_id","p1","content",obj("text","多少钱")),"upstream_receipt",obj("conversation_id","10","message_id","m1","seq",1)));
            Files.writeString(temp.resolve("receipts.json"),store.toString());
            BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            JsonNode snapshot=dynamic.deepCopy();
            ObjectNode binding=obj("customer_id","1","profile_id","p1","conversation_id","10","request_id","r1","profile_version",2,
                    "control_version",7,"business_control_version",1,"seq",1,"through_message_seq",1,"message_key","mk1","through_message_key","mk1","analysis_revision",0);
            ObjectNode purchase=obj("request_id","r1","purchase_intent_score",20,"binding",binding);
            ObjectNode concern=obj("binding",binding,"concerns",new Object[0],"intent",obj("text","询价"),"ai_action_suggestion",obj("text","直接报价"));
            ((ObjectNode)concern.path("binding")).put("profile_version",2L);
            ObjectNode score=obj("original_request_id","r1","binding",binding,"current_round_score",new java.math.BigDecimal("61.0"),"initial_stage","LV1","current_stage","LV4");
            ObjectNode projectedTarget=target.deepCopy();projectedTarget.put("source","profile_snapshot");
            ((ObjectNode)score.path("binding")).put("target_id","T").put("target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(projectedTarget)));
            concern.set("execution_binding",score.path("binding").deepCopy());
            for(int length:new int[]{4097,8001,32769}) {
                String reply=" \n"+"答".repeat(length)+"？？ https://example.test/product?a=1&b=2 \n";
                FullSalesAnalysisPayload.validateReply(reply);
                ObjectNode full=FullSalesAnalysisPayload.build(snapshot,purchase,concern,score,reply,"r1");
                check(full.path("analysis").size()==10,"long reply retains complete replacement contract");
                check(full.path("analysis").path("recommended_script").asText().equals(reply),"reply is not trimmed, limited, or rewritten: "+length);
            }
            for(String field:new String[]{"target_hash","analysis_revision","business_control_version"}) {
                ObjectNode tampered=concern.deepCopy();
                ObjectNode executed=(ObjectNode)tampered.path("execution_binding");
                if(field.equals("target_hash"))executed.put(field,"tampered-target");else executed.put(field,999);
                rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,tampered,score,"本轮回复"),
                        "changed concern execution binding accepted: "+field);
                check(writes.get()==0,"changed execution binding must not POST: "+field);
            }
            rejectWrite.set(422);
            rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复"),"upstream failure must remain a real failure");
            String persistenceKey=base+"|5|full-sales-analysis|1|r1";
            JsonNode failed=JSON.readTree(Files.readString(temp.resolve("receipts.json"))).path(persistenceKey);
            check(failed.path("persistence_status").asText().equals("failed")&&failed.path("error_stage").asText().equals("upstream_submit")
                    &&failed.path("error_status").asInt()==422&&!failed.has("upstream_receipt"),"failed upstream submission is durable, never saved");
            check(failed.path("payload").path("analysis").path("recommended_script").asText().equals("本轮回复"),"failed persistence preserves generated reply");
            rejectWrite.set(0);
            JsonNode saved=gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复");
            check(saved.path("persistence_status").asText().equals("saved")&&writes.get()==1,"saved after independent GET");
            check(!saved.has("error")&&!saved.has("error_stage"),"successful original-request recovery clears failure fields");
            JsonNode analysis=saved.path("payload").path("analysis");
            check(analysis.path("customer_states").isArray()&&analysis.path("customer_states").isEmpty(),"states deferred");
            check(analysis.path("emotion_score").isNull()&&analysis.path("predicted_repurchase_rate").isNull()&&analysis.path("calibration_metadata").isNull(),"explicit uncalibrated nulls");
            check(analysis.path("recommended_script").asText().equals("本轮回复")&&analysis.path("purchase_intent_score").asInt()==20,"new round, never stale saved values");
            gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复");check(writes.get()==1,"idempotent saved readback no POST");
            for(String field:new String[]{"target_hash","analysis_revision","business_control_version"}) {
                ObjectNode tampered=concern.deepCopy();
                ObjectNode executed=(ObjectNode)tampered.path("execution_binding");
                if(field.equals("target_hash"))executed.put(field,"changed-after-save");else executed.put(field,999);
                rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,tampered,score,"本轮回复"),
                        "saved receipt bypassed changed concern execution binding: "+field);
                check(writes.get()==1,"changed saved binding must not POST: "+field);
            }
            gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复");
            check(writes.get()==1,"restored concern execution binding remains idempotent without POST");
            BusinessGateway restarted=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
            restarted.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复");check(writes.get()==1,"restart durable receipt");
            rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"改后回复"),"changed retry accepted");
            for(String field:FullSalesAnalysisPayload.READBACK_FIELDS){mismatch.set(field);rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复"),"tampered readback accepted: "+field);}mismatch.set("");
            failed=JSON.readTree(Files.readString(temp.resolve("receipts.json"))).path(persistenceKey);
            check(failed.path("persistence_status").asText().equals("failed")&&failed.path("error_stage").asText().equals("readback")
                    &&failed.has("upstream_receipt"),"readback failure retains original upstream receipt and actual failure");
            gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,purchase,concern,score,"本轮回复");
            check(writes.get()==1,"readback recovery does not submit a second analysis");
            ObjectNode wrong=purchase.deepCopy();((ObjectNode)wrong.path("binding")).put("profile_version",3);
            rejected(()->gateway.saveFullSalesAnalysis("1","10","r1",1,"多少钱",snapshot,wrong,concern,score,"本轮回复"),"cross snapshot accepted");
            ObjectNode stale=dynamic.deepCopy();((ObjectNode)stale.path("sync_context")).put("analysis_revision",0);
            ObjectNode nextPurchase=purchase.deepCopy();nextPurchase.put("request_id","r2");((ObjectNode)nextPurchase.path("binding")).put("request_id","r2");
            ObjectNode nextConcern=concern.deepCopy();((ObjectNode)nextConcern.path("binding")).put("request_id","r2");
            ((ObjectNode)nextConcern.path("execution_binding")).put("request_id","r2");
            ObjectNode nextScore=score.deepCopy();nextScore.put("original_request_id","r2");((ObjectNode)nextScore.path("binding")).put("request_id","r2");
            store=(ObjectNode)JSON.readTree(Files.readString(temp.resolve("receipts.json")));store.set(base+"|5|web-1-2|1|r2",obj("conversation_id","10","receipt",obj("seq",1),"body",obj("text","多少钱"),"payload",obj("message_key","mk1","customer_id","1","enterprise_id","5","sender_type",1,"message_type",1,"customer_profile_id","p1","content",obj("text","多少钱")),"upstream_receipt",obj("conversation_id","10","message_id","m1","seq",1)));Files.writeString(temp.resolve("receipts.json"),store.toString());
            rejected(()->gateway.saveFullSalesAnalysis("1","10","r2",1,"多少钱",stale,nextPurchase,nextConcern,nextScore,"本轮回复"),"stale CAS accepted");check(writes.get()==1,"no stale write");
            // Upstream history deliberately omits message_key: official receipts restore it.
            check(gateway.businessMessages("1",java.util.Map.of()).path("items").get(0).path("message_key").asText().equals("mk1"),"formal customer key recovered");
            check(gateway.businessPanel("1").path("customer_analysis_binding").path("status").asText().equals("current"),"READY original customer projection");
            String scope=RoundScoreAgent.hash(Integer.toHexString(base.hashCode())+"|5|2|1|10");
            String replyClient="harness-reply-"+RoundScoreAgent.hash(scope+"|r1");
            store=(ObjectNode)JSON.readTree(Files.readString(temp.resolve("receipts.json")));
            String replyReceiptKey=base+"|5|web-3-2|1|"+replyClient;
            store.set(replyReceiptKey,obj("conversation_id","10","body",obj("client_message_id",replyClient,"text","本轮回复"),
                    "payload",obj("customer_id","1","enterprise_id","5","sender_type",3,"message_type",1,"message_key","mk2","customer_profile_id","p1","content",obj("text","本轮回复")),
                    "upstream_receipt",obj("conversation_id","10","message_id","m2","seq",2),
                    "receipt",obj("status","visible","conversation_id","10","message_id","m2","seq",2)));
            Files.writeString(temp.resolve("receipts.json"),store.toString());
            history.add(obj("conversation_id","10","message_id","m2","seq",2,"sender_type",3,"message_type",1,"content",obj("text","本轮回复"),"customer_profile_id","p1"));
            latest.set(2);ctx.put("through_message_key","mk2");dynamic.put("analysis_status","STALE");
            JsonNode projected=gateway.businessPanel("1");
            check(projected.path("dynamics").path("analysis_status").asText().equals("STALE"),"upstream stale retained");
            check(projected.path("dynamics").path("customer_analysis_binding").equals(projected.path("customer_analysis_binding")),"frontend and status binding agree");
            check(projected.path("customer_analysis_binding").path("through_message_key").asText().equals("mk1")&&projected.path("customer_analysis_binding").path("through_message_seq").asInt()==1,"own reply retains customer binding");
            JsonNode status=gateway.route("GET","/api/business/customers/1/analysis/status",java.util.Map.of(),obj());
            check(status.path("analyzed_through_seq").asInt()==1&&status.path("through_message_key").asText().equals("mk1"),"status retains original customer watermark");
            check(projected.path("customer_concern_binding").path("status").asText().equals("current"),"own AI reply preserves saved concern");
            control.set(7);ctx.put("control_version",7);
            projected=gateway.businessPanel("1");
            check(projected.path("customer_analysis_binding").isNull(),"changed reception control still fences general analysis");
            check(projected.path("customer_concern_binding").path("through_message_seq").asInt()==1,"reception changes preserve concern for the same latest customer message");
            check(projected.path("customer_concern_binding").equals(projected.path("dynamics").path("customer_concern_binding")),"concern binding agrees across panel and dynamics");
            status=gateway.route("GET","/api/business/customers/1/analysis/status",java.util.Map.of(),obj());
            check(status.path("customer_concern_binding").equals(projected.path("customer_concern_binding")),"status exposes the same concern binding");
            // More than one history page of sales replies must not hide the latest customer's concern.
            for(int seq=3;seq<=102;seq++)history.add(obj("conversation_id","10","message_id","m"+seq,"message_key","mk"+seq,
                    "seq",seq,"sender_type",3,"message_type",1,"content",obj("text","补充说明"),"customer_profile_id","p1"));
            latest.set(102);ctx.put("through_message_key","mk102");
            check(gateway.businessPanel("1").path("customer_concern_binding").path("status").asText().equals("current"),"paged sales replies preserve unresolved customer concern");
            history.add(obj("conversation_id","10","message_id","m103","message_key","mk103","seq",103,"sender_type",1,"message_type",1,
                    "content",obj("text","我不担心了"),"customer_profile_id","p1"));latest.set(103);ctx.put("through_message_key","mk103");
            check(gateway.businessPanel("1").path("customer_concern_binding").isNull(),"new customer evidence cannot inherit the previous concern binding");
            while(history.size()>2)history.remove(history.size()-1);
            latest.set(2);ctx.put("through_message_key","mk2");control.set(1);ctx.put("control_version",1);
            ((ObjectNode)history.get(1)).put("sender_type",2);
            projected=gateway.businessPanel("1");
            check(projected.path("customer_analysis_binding").isNull(),"human intervening blocks general projection");
            check(projected.path("customer_concern_binding").path("status").asText().equals("current"),"a sales response alone does not resolve customer concern");
            ((ObjectNode)history.get(1)).put("sender_type",3);
            profile.put("version_no",3);projected=gateway.businessPanel("1");
            check(projected.path("customer_analysis_binding").isNull()&&projected.path("customer_concern_binding").isNull(),"changed profile blocks both projections");profile.put("version_no",2);
            ((ObjectNode)target.path("products").get(0)).put("price",99);
            profile.set("target_snapshot",target);dynamic.set("repurchase_target",target);
            projected=gateway.businessPanel("1");
            check(projected.path("customer_analysis_binding").isNull()&&projected.path("customer_concern_binding").isNull(),"changed target facts blocks both projections");
            ((ObjectNode)target.path("products").get(0)).remove("price");profile.set("target_snapshot",target);dynamic.set("repurchase_target",target);
            ((ObjectNode)history.get(1)).put("message_id","other-ai");check(gateway.businessPanel("1").path("customer_analysis_binding").isNull(),"other AI receipt blocks projection");((ObjectNode)history.get(1)).put("message_id","m2");
            latest.set(3);check(gateway.businessPanel("1").path("customer_analysis_binding").isNull(),"new message blocks projection");latest.set(2);
            mismatch.set("intent");check(gateway.businessPanel("1").path("customer_analysis_binding").isNull(),"changed analysis blocks projection");mismatch.set("");
            mismatch.set("concern");check(gateway.businessPanel("1").path("customer_concern_binding").isNull(),"changed saved concern must be independently revalidated");mismatch.set("");
            check(writes.get()==1,"all concern display projections are read-only");
            System.out.println("顾虑展示绑定通过：自身AI回复、接待版本变化、跨页销售回复保留；新客户消息、画像、目标及顾虑变更拒绝；无额外业务写入。");
            System.out.println("客户分析绑定投影通过：正式消息key回收、STALE保留、本轮AI回执与原客户水位、人工/其他AI/新消息/画像/目标/分析变更拒绝。");
            System.out.println("完整分析契约通过：本轮10字段、长正文原文、失败持久记录、原请求绑定、CAS拒绝、幂等及重启回读、9字段逐项失配拒绝。");
        }finally{server.stop(0);}
    }
}
