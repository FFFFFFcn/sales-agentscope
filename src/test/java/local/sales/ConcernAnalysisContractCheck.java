package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public final class ConcernAnalysisContractCheck {
    static ObjectNode input(String text,String request) throws Exception {
        ObjectNode input=(ObjectNode)ConcernAnalysisContext.JSON.readTree("""
          {"binding":{"scope":"synthetic","customer_id":"test-customer","profile_id":"test-profile","conversation_id":"test-conversation","request_id":"REQ","message_key":"m2","seq":2,"profile_version":1},
           "messages":[{"message_key":"m1","seq":1,"role":"customer","text":"怕买了没用"},{"message_key":"m2","seq":2,"role":"customer","text":"TEXT"}],
           "current_message":{"message_key":"m2","seq":2,"role":"customer","text":"TEXT"},"business_materials":{"price":"合成测试资料：商品A售价100元"}}
          """);
        ((ObjectNode)input.path("binding")).put("request_id",request);
        ((ObjectNode)input.path("messages").get(1)).put("text",text);
        ((ObjectNode)input.path("current_message")).put("text",text);
        return input;
    }
    static String result(String text,String state) throws Exception {
        ObjectNode value=ConcernAnalysisContext.JSON.createObjectNode();
        value.putObject("intent").put("text","咨询").put("evidence",text);
        var concern=value.putArray("concerns").addObject().put("type","效果").put("description","效果担忧").put("state",state);
        concern.putArray("evidence").addObject().put("message_key","m2").put("quote",text);
        value.putObject("ai_action_suggestion").put("text","核对资料后回应担忧").putArray("material_keys");
        return value.toString();
    }
    interface Check {void run() throws Exception;}
    static void reject(Check action) throws Exception {
        try {action.run();}catch(IOException expected){return;}throw new AssertionError("invalid contract accepted");
    }
    static void check(boolean ok,String message) {if(!ok)throw new AssertionError(message);}
    public static void main(String[] args) throws Exception {
        // Fixtures test contracts, not model understanding accuracy.
        for(var test:new String[][]{{"怕买了没用","active"},{"不怕没用","negated"},{"现在不担心了","resolved"},{"我朋友怕没用","reported"},{"刚说错了。我担心价格","active"}}) {
            var input=input(test[0],"test-"+test[1]); ConcernAnalysisAgent.validateInput(input);
            check(ConcernAnalysisContext.validate(result(test[0],test[1]),input).path("concerns").get(0).path("state").asText().equals(test[1]),"state");
        }
        String consultation="{\"intent\":{\"text\":\"询价\",\"evidence\":\"多少钱\"},\"concerns\":[],\"ai_action_suggestion\":{\"text\":\"直接依据价格资料报价\",\"material_keys\":[\"price\"]}}";
        check(ConcernAnalysisContext.validate(consultation,input("多少钱","price")).path("concerns").isEmpty(),"pure consultation");
        var multi=(ObjectNode)ConcernAnalysisContext.JSON.readTree(result("太贵了。怕买了没用","active"));
        var second=multi.withArray("concerns").addObject().put("type","预算").put("description","预算限制").put("state","active");
        second.putArray("evidence").addObject().put("message_key","m2").put("quote","太贵了");
        check(ConcernAnalysisContext.validate(multi.toString(),input("太贵了。怕买了没用","multi")).path("concerns").size()==2,"multiple concerns");
        var continuing=(ObjectNode)ConcernAnalysisContext.JSON.readTree(result("还是担心","active"));
        ((ObjectNode)continuing.path("concerns").get(0)).withArray("evidence").addObject().put("message_key","m1").put("quote","怕买了没用");
        check(ConcernAnalysisContext.validate(continuing.toString(),input("还是担心","continuing")).path("concerns").get(0).path("evidence").size()==2,"history references");
        reject(()->ConcernAnalysisContext.validate(result("编造证据","active"),input("多少钱","fabricated")));
        reject(()->ConcernAnalysisContext.validate(consultation.replace("price","missing"),input("多少钱","material")));
        reject(()->ConcernAnalysisContext.validate(consultation+" {}",input("多少钱","trailing")));
        reject(()->ConcernAnalysisContext.validate(consultation.replace("\"concerns\":[]","\"concerns\":[],\"concerns\":[]"),input("多少钱","duplicate")));
        var assistant=input("还是担心","assistant"); ((ObjectNode)assistant.path("messages").get(0)).put("role","assistant");
        reject(()->ConcernAnalysisContext.validate(continuing.toString(),assistant));
        var stale=input("多少钱","stale");((ObjectNode)stale.path("binding")).put("seq",1);reject(()->ConcernAnalysisAgent.validateInput(stale));
        var noCurrent=(ObjectNode)ConcernAnalysisContext.JSON.readTree(continuing.toString());
        ((ObjectNode)noCurrent.path("concerns").get(0)).withArray("evidence").remove(0);
        ((ObjectNode)noCurrent.path("intent")).put("text","询问到货时间").put("evidence","几天能到");
        check(ConcernAnalysisContext.validate(noCurrent.toString(),input("几天能到","old"))
                .path("concerns").get(0).path("evidence").get(0).path("message_key").asText().equals("m1"),
                "historical unresolved concern must allow history-only evidence");
        var duplicateEvidence=noCurrent.deepCopy();
        ((ObjectNode)duplicateEvidence.path("concerns").get(0)).withArray("evidence")
                .add(duplicateEvidence.path("concerns").get(0).path("evidence").get(0).deepCopy());
        reject(()->ConcernAnalysisContext.validate(duplicateEvidence.toString(),input("几天能到","duplicate-evidence")));
        var missingHistory=noCurrent.deepCopy();
        ((ObjectNode)missingHistory.path("concerns").get(0).path("evidence").get(0)).put("message_key","missing");
        reject(()->ConcernAnalysisContext.validate(missingHistory.toString(),input("几天能到","missing-history")));
        var forgedHistory=noCurrent.deepCopy();
        ((ObjectNode)forgedHistory.path("concerns").get(0).path("evidence").get(0)).put("quote","历史中不存在的顾虑");
        reject(()->ConcernAnalysisContext.validate(forgedHistory.toString(),input("几天能到","forged-history")));
        ObjectNode source=ConcernAnalysisContext.JSON.createObjectNode();source.putArray("prior_messages").addObject()
                .put("message_id","m1").put("seq",1).put("role","customer").put("text","怕买了没用");
        source.putArray("knowledge").addObject().put("content","商品A售价100元");
        source.putObject("business_panel").putObject("dynamics").put("ai_action_suggestion","旧的销售建议");
        source.withObject("/business_panel").putObject("target").put("target_id","target-1")
                .put("name","合成目标").putArray("products").addObject().put("product_id","product-a").put("price",100);
        ObjectNode task=ConcernAnalysisContext.JSON.createObjectNode().put("through_seq",2);
        task.putObject("analysis_binding").put("through_message_key","m2").put("profile_id","p1").put("profile_version",1);
        ObjectNode customer=ConcernAnalysisContext.JSON.createObjectNode().put("customer_id","c1");
        ObjectNode adapted=ConcernHarnessAdapter.input("business-scope","conv","req","还是担心",source,task,customer);
        check(adapted.path("messages").size()==2&&!adapted.path("business_materials").toString().contains("旧的销售建议"),"adapter facts and history");
        check(adapted.path("binding").path("profile_id").asText().equals("p1"),"adapter profile binding");
        ObjectNode explicitBinding=((ObjectNode)task.path("analysis_binding")).deepCopy().put("profile_id","p2");
        task.remove("analysis_binding");
        check(ConcernHarnessAdapter.input("business-scope","conv","req","还是担心",source,task,customer,explicitBinding)
                .path("binding").path("profile_id").asText().equals("p2"),"explicit common binding without purchase analysis");
        check(adapted.path("business_materials").hasNonNull("target-context")
                &&adapted.path("business_materials").path("target-context").asText().contains("target-1")
                &&adapted.path("business_materials").path("target-products").asText().contains("product-a"),
                "target context and product facts retained");
        ObjectNode longSource=source.deepCopy();
        var history=longSource.putArray("prior_messages");
        for(int index=1;index<=240;index++)history.addObject().put("message_id","h"+index).put("seq",index)
                .put("role",index%2==0?"assistant":"user").put("text","历史消息"+index);
        ObjectNode longTask=task.deepCopy().put("through_seq",241);
        ObjectNode longBinding=explicitBinding.deepCopy().put("through_message_key","m241");
        ObjectNode complete=ConcernHarnessAdapter.input("business-scope","conv","long-history","几天能到",longSource,longTask,customer,longBinding);
        check(complete.path("messages").size()==241,"must not truncate history to latest 100");
        check(complete.path("messages").get(0).path("message_key").asText().equals("h1")
                &&complete.path("messages").get(0).path("role").asText().equals("customer")
                &&complete.path("messages").get(239).path("role").asText().equals("assistant"),"history order and both speaker roles");
        var invalidKey=source.deepCopy();((ObjectNode)invalidKey.path("prior_messages").get(0)).remove("message_id");
        reject(()->ConcernHarnessAdapter.input("business-scope","conv","bad-key","几天能到",invalidKey,task,customer,explicitBinding));
        var invalidText=source.deepCopy();((ObjectNode)invalidText.path("prior_messages").get(0)).put("text","");
        reject(()->ConcernHarnessAdapter.input("business-scope","conv","bad-text","几天能到",invalidText,task,customer,explicitBinding));
        var invalidRole=source.deepCopy();((ObjectNode)invalidRole.path("prior_messages").get(0)).put("role","unknown");
        reject(()->ConcernHarnessAdapter.input("business-scope","conv","bad-role","几天能到",invalidRole,task,customer,explicitBinding));
        var invalidSequence=source.deepCopy();((ObjectNode)invalidSequence.path("prior_messages").get(0)).put("seq",2);
        reject(()->ConcernHarnessAdapter.input("business-scope","conv","bad-sequence","几天能到",invalidSequence,task,customer,explicitBinding));
        for(var invalidSeq:new com.fasterxml.jackson.databind.JsonNode[]{ConcernAnalysisContext.JSON.getNodeFactory().textNode("1"),
                ConcernAnalysisContext.JSON.getNodeFactory().numberNode(1.5)}) {
            var invalidNumeric=source.deepCopy();((ObjectNode)invalidNumeric.path("prior_messages").get(0)).set("seq",invalidSeq);
            reject(()->ConcernHarnessAdapter.input("business-scope","conv","nonintegral-sequence","几天能到",invalidNumeric,task,customer,explicitBinding));
        }
        var mediaSource=source.deepCopy();
        ((ObjectNode)mediaSource.path("prior_messages").get(0)).put("text","").put("message_type",2).put("resource_id","image-resource");
        var mediaInput=ConcernHarnessAdapter.input("business-scope","conv","media-history","几天能到",mediaSource,task,customer,explicitBinding);
        check(mediaInput.path("messages").size()==2&&mediaInput.path("messages").get(0).path("text").asText().equals(ConcernHarnessAdapter.UNREADABLE_MEDIA)
                &&mediaInput.path("messages").get(0).path("seq").asInt()==1,"unreadable media retains history position and identity");
        var mediaEvidence=noCurrent.deepCopy();
        ((ObjectNode)mediaEvidence.path("concerns").get(0).path("evidence").get(0)).put("quote",ConcernHarnessAdapter.UNREADABLE_MEDIA);
        reject(()->ConcernAnalysisContext.validate(mediaEvidence.toString(),mediaInput));
        var historicalProjected=ConcernSavePayload.fields(ConcernAnalysisContext.validate(noCurrent.toString(),input("几天能到","projection")));
        check(historicalProjected.path("concern").path("evidence").asText().equals("怕买了没用"),"history-only active projected to business concern");
        var oversized=multi.deepCopy();
        ((ObjectNode)oversized.path("concerns").get(0)).put("description","甲".repeat(2100));
        ((ObjectNode)oversized.path("concerns").get(1)).put("description","乙".repeat(2100));
        reject(()->ConcernSavePayload.fields(oversized));
        var oversizedEvidence=multi.deepCopy();
        ((ObjectNode)oversizedEvidence.path("concerns").get(0).path("evidence").get(0)).put("quote","甲".repeat(2100));
        ((ObjectNode)oversizedEvidence.path("concerns").get(1).path("evidence").get(0)).put("quote","乙".repeat(2100));
        reject(()->ConcernSavePayload.fields(oversizedEvidence));
        var directory=Files.createTempDirectory("concern-contract-");
        try {
            AtomicInteger calls=new AtomicInteger();
            var agent=new ConcernAnalysisAgent(directory,in->{calls.incrementAndGet();return consultation;});
            var original=input("多少钱","same");var saved=agent.analyze(original);
            check(saved.path("status").asText().equals("completed"),"saved result");
            check(saved.path("input_hash").asText().equals(RoundScoreAgent.hash(RoundScoreAgent.canonical(original)))
                    &&saved.path("query").asText().equals(ConcernAnalysisContext.query(original))
                    &&saved.path("prompt_version").asText().equals(ConcernAnalysisContext.VERSION)
                    &&saved.path("model_configuration").path("source").asText().equals("injected_runner"),"journal metadata independent readback");
            ObjectNode boundInput=input("多少钱","execution-bound");
            ObjectNode execution=ConcernAnalysisContext.JSON.createObjectNode().put("target_id","target-a").put("target_hash","hash-a")
                    .put("analysis_revision",1).put("business_control_version",2);
            ObjectNode bound=agent.analyze(boundInput,execution);
            check(bound.path("execution_binding").equals(execution)&&bound.path("analysis").path("execution_binding").equals(execution),
                    "backend execution binding retained in record and analysis");
            int afterBound=calls.get();
            check(agent.analyze(boundInput,execution).equals(bound)&&calls.get()==afterBound,"same execution binding no replay");
            var alteredExecution=execution.deepCopy().put("target_hash","tampered");
            reject(()->agent.analyze(boundInput,alteredExecution));
            check(calls.get()==afterBound,"changed execution binding rejected before model");
            check(agent.analyze(original).equals(saved)&&calls.get()==afterBound,"duplicate must not replay");
            var changed=input("多少钱","same");((ObjectNode)changed.path("binding")).put("profile_id","new-profile");reject(()->agent.analyze(changed));
            var failing=new ConcernAnalysisAgent(directory,in->"not JSON");var bad=input("多少钱","failed");
            var failed=failing.analyze(bad);check(failed.path("raw").asText().equals("not JSON")&&failed.has("error"),"preserve raw failure");
            check(failing.analyze(bad).equals(failed),"failed request no replay");
            var reloaded=new ConcernAnalysisAgent(directory,in->{throw new AssertionError("restart replayed");});
            check(reloaded.analyze(original).equals(saved),"independent readback after restart");
            check(reloaded.analyze(boundInput,execution).equals(bound),"execution metadata survives independent restart readback");
            check(ConcernAnalysisContext.inject("历史和客户原文",(ObjectNode)saved.path("analysis")).startsWith("历史和客户原文"),"preserve reply input");
            CountDownLatch entered=new CountDownLatch(2),release=new CountDownLatch(1);
            AtomicInteger concurrentCalls=new AtomicInteger();
            var concurrent=new ConcernAnalysisAgent(directory,in->{
                concurrentCalls.incrementAndGet();entered.countDown();
                if(!release.await(10,TimeUnit.SECONDS))throw new IOException("test_release_timeout");
                return consultation;
            });
            var firstInput=input("多少钱","parallel-a");
            var secondInput=input("多少钱","parallel-b");
            ((ObjectNode)secondInput.path("binding")).put("customer_id","another-customer");
            try(var executor=Executors.newFixedThreadPool(2)) {
                var first=executor.submit(()->concurrent.analyze(firstInput));
                var secondFuture=executor.submit(()->concurrent.analyze(secondInput));
                try {
                    check(entered.await(5,TimeUnit.SECONDS),"independent customers must enter model concurrently");
                    var duplicateAgent=new ConcernAnalysisAgent(directory,in->{throw new AssertionError("concurrent duplicate replayed");});
                    try {duplicateAgent.analyze(firstInput);throw new AssertionError("running original request accepted");}
                    catch(IOException busy) {check(busy.getMessage().equals("concern_request_busy"),"same request lease");}
                } finally {release.countDown();}
                check(first.get(5,TimeUnit.SECONDS).path("status").asText().equals("completed"),"first concurrent result");
                check(secondFuture.get(5,TimeUnit.SECONDS).path("status").asText().equals("completed"),"second concurrent result");
            }
            check(concurrent.analyze(firstInput).path("status").asText().equals("completed")&&concurrentCalls.get()==2,"completed concurrent request no replay");
        } finally {
            try(var files=Files.list(directory)){for(var file:files.toList())Files.delete(file);}Files.delete(directory);
        }
        System.out.println("顾虑联合分析契约检查通过：咨询、多个顾虑、否定/纠正/解决/转述、纯历史顾虑证据、重复/伪证据拒绝、240条完整历史、资料与目标、绑定冲突、持久化回读和失败不重放。此检查不是模型准确率评测。");
    }
}
