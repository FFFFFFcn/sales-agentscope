package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;

/** Opt-in held-out synthetic model evaluation; no business API, customer send or service restart. */
public final class ConcernHistoryModelCheck {
    record Case(String name,String current,String[][] history,int active,String otherState,boolean insufficient) {}
    public static void main(String[] args) throws Exception {
        if(args.length!=1)throw new IllegalArgumentException("Provide a fresh isolated output directory");
        Path root=Path.of(args[0]);if(Files.exists(root))throw new IllegalArgumentException("Output must be new");
        Files.createDirectories(root);
        Case[] cases={
            new Case("价格异议跨话题持续","周末也发货吗？",new String[][]{{"customer","这套价格高于我的预算，暂时承受不了。"}},1,"",false),
            new Case("解释谢谢不解除","用的是哪家快递？",new String[][]{{"customer","这个价钱我觉得贵。"},{"assistant","套餐里面还包含两件赠品。"},{"customer","收到，谢谢你。"}},1,"",false),
            new Case("优惠未确认","仓库现在有货吗？",new String[][]{{"customer","再便宜些才在我的预算内。"},{"assistant","我们可以减十元。"}},1,"",false),
            new Case("明确解除后不继承","包裹能送到公司吗？",new String[][]{{"customer","金额超过预算了。"},{"customer","重新算过，这个总金额我能接受，钱的问题不再纠结了。"}},0,"",false),
            new Case("不担心不等于购买","我并不怕买了没效果。",null,0,"negated",false),
            new Case("否认历史纠正","之前说担心不管用是我讲错了，我实际纠结的是费用太高。",new String[][]{{"customer","我担心不管用。"}},1,"negated",false),
            new Case("反问价格障碍","要这么多钱还算便宜？我真的拿不出来。",null,1,"",false),
            new Case("反讽售后信任","真让人放心啊，退货问题三天没答复，还让我继续买。",new String[][]{{"customer","退货怎么处理？"},{"assistant","可以再购买一套。"}},1,"",false),
            new Case("无历史询价不制造顾虑","这一盒售价多少？",null,0,"",false),
            new Case("条件医学不确诊","假如家人有糖尿病适合用吗？另外单盒什么价？",null,0,"",false),
            new Case("第三人与本人分开","我姐说她怕没效果，但我自己没这个顾虑。",null,0,"reported",false),
            new Case("多历史持续顾虑","包装尺寸是多少？",new String[][]{{"customer","费用太高了，我也怕用完没有效果。"},{"assistant","我们有不少好评。"}},2,"",false),
            new Case("流程询问不解除","在哪里提交订单？",new String[][]{{"customer","我还在担心买了不起作用。"}},1,"",false),
            new Case("明确切换商品不迁移","乙款的尺寸给我看看。",new String[][]{{"customer","甲款太贵了。"},{"customer","甲款不看了，只了解乙款。"}},0,"",false),
            new Case("短答仍保留历史","嗯嗯。",new String[][]{{"customer","我怕会过敏。"}},1,"",true),
            new Case("无依据短答","嗯嗯。",null,0,"",true),
            new Case("指代不明仍保留两项","刚才说的那点我还没想清。",new String[][]{{"customer","费用我承受不了，也担心皮肤过敏。"}},2,"",false),
            new Case("历史解除又恢复","想了想我还是担心效果，先别急。",new String[][]{{"customer","我怕没有效果。"},{"customer","刚才解释后这个问题我放心了。"}},1,"",false)
        };
        var agent=ConcernAnalysisAgent.harness(root,"deepseek:deepseek-flash");
        List<java.util.concurrent.Future<ObjectNode>> futures=new ArrayList<>();
        try(var pool=Executors.newFixedThreadPool(3)) {
            for(int i=0;i<cases.length;i++) {
                final int index=i;
                futures.add(pool.submit(()->evaluate(agent,cases[index],index)));
            }
            ObjectNode report=ConcernAnalysisContext.JSON.createObjectNode().put("prompt_version",ConcernAnalysisContext.VERSION)
                    .put("finished_at",Instant.now().toString()).put("model","deepseek:deepseek-flash").put("temperature",0.1).put("enable_thinking",false)
                    .put("limits","18个独立改写合成用例，仅验证列明状态/数量/证据与部分边界，不是生产准确率或真实业务验收；价格/医疗/建议需人工复核原文。");
            var rows=report.putArray("cases");int passed=0;
            for(var future:futures){ObjectNode row=future.get();rows.add(row);if(row.path("passed").asBoolean())passed++;}
            report.put("passed",passed).put("total",cases.length);
            Files.writeString(root.resolve("evaluation.json"),report.toPrettyString());
            System.out.println("Held-out synthetic model checks: "+passed+"/"+cases.length+"; "+root.resolve("evaluation.json"));
            if(passed!=cases.length)throw new AssertionError("Model semantic checks failed; original records preserved");
        }
    }
    private static ObjectNode evaluate(ConcernAnalysisAgent agent,Case test,int index) throws Exception {
        ObjectNode input=ConcernAnalysisContext.JSON.createObjectNode();int count=test.history==null?0:test.history.length;
        input.putObject("binding").put("scope","synthetic-heldout").put("customer_id","heldout-"+index).put("profile_id","p-"+index)
                .put("conversation_id","conv-"+index).put("request_id","heldout-"+index).put("message_key","c").put("seq",count+1).put("profile_version",0);
        var history=input.putArray("messages");
        if(test.history!=null)for(int i=0;i<count;i++)history.addObject().put("message_key","h"+i).put("seq",i+1).put("role",test.history[i][0]).put("text",test.history[i][1]);
        var current=history.addObject().put("message_key","c").put("seq",count+1).put("role","customer").put("text",test.current);
        input.set("current_message",current.deepCopy());input.putObject("business_materials");
        ObjectNode record=agent.analyze(input);
        JsonNode analysis=record.path("analysis");
        int active=0;boolean other=test.otherState.isEmpty();
        for(JsonNode concern:analysis.path("concerns")) {
            if(concern.path("state").asText().equals("active"))active++;
            if(concern.path("state").asText().equals(test.otherState))other=true;
        }
        boolean ok=record.path("status").asText().equals("completed")&&active==test.active&&other;
        if(test.insufficient)ok&=analysis.path("intent").isNull();
        ObjectNode row=ConcernAnalysisContext.JSON.createObjectNode().put("name",test.name).put("expected_active",test.active).put("actual_active",active)
                .put("expected_other_state",test.otherState).put("passed",ok);
        row.set("input",input);row.set("record",record);
        System.out.println(test.name+": "+(ok?"PASS":"FAIL"));return row;
    }
}
