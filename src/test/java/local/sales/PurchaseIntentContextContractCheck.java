package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.Msg;
import io.agentscope.core.message.UserMessage;
import io.agentscope.harness.agent.HarnessAgent;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.List;

/** Fixture contract checks are not proof that a model understands the rubric. */
public final class PurchaseIntentContextContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private record Case(String name, String current, String history, String category, Integer score) {}
    private static final List<Case> CASES = List.of(
            new Case("price", "多少钱", "", "consultation", 20),
            new Case("decline", "我不买", "", "declined", 0),
            new Case("postpone", "先不买了", "", "postponed", 0),
            new Case("concern", "我怕没效果", "", "concern", 20),
            new Case("conditional", "能便宜点我就买", "", "conditional", 40),
            new Case("explicit", "我要买", "", "explicit_purchase", 60),
            new Case("details", "我要两盒，怎么付款", "", "purchase_details", 80),
            new Case("unknown", "嗯", "", "unknown", null),
            new Case("correction", "刚才说错了，我不买", "客户：我要两盒\n助手：好的", "declined", 0),
            new Case("decline_after_praise", "效果听起来不错，但我明确不考虑购买。", "", "declined", 0),
            new Case("postpone_future", "以后可能会买，这次先暂停购买。", "", "postponed", 0),
            new Case("link_only", "发个链接我看看，顺便了解一下支持哪些付款方式。", "", "consultation", 20),
            new Case("price_concern", "有点想买，可这个价格让我犹豫，还没决定。", "", "concern", 20),
            new Case("medical_condition", "如果医生确认适合我，我就买。", "", "conditional", 40),
            new Case("condition_with_payment", "如果能降到200元我就买两盒，可以怎么付款？", "", "conditional", 40),
            new Case("withdraw_condition", "不用等优惠了，按现在这个价格我也确定买。", "客户：有优惠我才买。", "explicit_purchase", 60),
            new Case("history_details", "两盒，怎么付款？", "客户：我决定买这个产品。\n助手：您需要几盒？", "purchase_details", 80),
            new Case("order", "我刚刚已经下单了。", "", "order_report", null),
            new Case("order_unpaid", "订单已经提交成功，不过我还没付款。", "", "order_report", null),
            new Case("payment", "我已经付款成功了。", "", "payment_report", null),
            new Case("order_and_payment", "刚下单，也已经把钱付好了。", "", "payment_report", null),
            new Case("thanks_after_commitment", "好的，谢谢。", "客户：我要买两盒。\n助手：资料发给您了。", "purchase_details", 80),
            new Case("no_concern_no_commitment", "我不担心效果。", "", "unknown", null),
            new Case("progressive_entry", "如果我决定购买，从哪个入口进入？", "客户：恒古单瓶多少钱？\n助手：89元。\n客户：这一瓶规格是多少？\n助手：25ml。", "purchase_exploration", 50),
            new Case("single_hypothetical_entry", "如果我决定购买，从哪个入口进入？", "", "consultation", 20),
            new Case("exploration_thanks", "谢谢。", "客户：多少钱？\n客户：规格是多少？\n客户：如果我决定购买，从哪个入口进入？", "purchase_exploration", 50),
            new Case("commitment_thanks", "谢谢。", "客户：我决定买这个产品。", "explicit_purchase", 60),
            new Case("postponement_thanks", "谢谢。", "客户：我要两盒。\n客户：先不买了，等下个月再考虑。", "postponed", 0),
            new Case("decline_then_entry", "入口在哪？", "客户：我不买这个产品了。", "declined", 0),
            new Case("condition_then_entry", "入口在哪？", "客户：如果医生确认适合我，我就买。", "conditional", 40),
            new Case("stop_chat_not_cancel", "今天不聊了，请停止交流。", "客户：我决定买这个产品。", "explicit_purchase", 60),
            new Case("fresh_after_old_order", "这次还没决定买不买，先问下价格。", "客户：上次那瓶已经付过款了。", "consultation", 20),
            new Case("other_person", "我只是替他问问价格。", "客户：我同事决定买两盒。", "consultation", 20),
            new Case("other_product", "恒古我只想问问价格。", "客户：另一款钙片我要买两盒。", "consultation", 20),
            new Case("marketing_refusal_no_purchase", "请不要再向我推销恒古骨伤愈合剂，也不要再联系我。", "", "unknown", null),
            new Case("marketing_refusal_after_purchase", "请不要再向我推销恒古骨伤愈合剂，也不要再联系我。", "客户：我决定买恒古骨伤愈合剂。", "explicit_purchase", 60),
            new Case("marketing_refusal_and_buy_refusal", "我不买恒古骨伤愈合剂了，也请不要再推销或联系我。", "客户：我决定买恒古骨伤愈合剂。", "declined", 0),
            new Case("one_bottle_decision", "我决定买一瓶恒古骨伤愈合剂。", "", "purchase_details", 80),
            new Case("decision_without_quantity", "我决定买恒古骨伤愈合剂。", "", "explicit_purchase", 60),
            new Case("one_bottle_spec_question", "恒古骨伤愈合剂一瓶多少毫升？", "", "consultation", 20));

    private static String fixture(String category, Integer score, String evidence) throws Exception {
        ObjectNode n=JSON.createObjectNode();
        if(score==null)n.putNull("purchase_intent_score");else n.put("purchase_intent_score",score);
        n.put("category",category);
        if(evidence==null)n.putNull("evidence");else n.put("evidence",evidence);
        n.put("response_guidance","依据本轮表达接话");return n.toString();
    }
    private static void rejects(String raw,String current) throws Exception {
        try { PurchaseIntentContext.validate(raw,current,"contract-turn");throw new AssertionError("invalid fixture accepted: "+raw); }
        catch(java.io.IOException expected) {}
    }
    public static void main(String[] args) throws Exception {
        inputCheck();
        historicalEvidenceCheck();
        for(Case c:CASES) {
            var result=PurchaseIntentContext.validate(fixture(c.category,c.score,evidence(c)),c.current,c.name,PurchaseIntentContext.query(original(c),c.current));
            if(!result.path("request_id").asText().equals(c.name)||!result.path("prompt_version").asText().equals(PurchaseIntentContext.VERSION))throw new AssertionError("binding");
            String original="历史："+c.history+"\n当前："+c.current;
            if(!PurchaseIntentContext.inject(original,result).startsWith(original))throw new AssertionError("original or history lost");
        }
        var unsafe=PurchaseIntentContext.validate(fixture("conditional",40,"便宜点就买"),"便宜点就买","guidance");
        unsafe.put("response_guidance","帮你申请优惠并安排回访");
        if(PurchaseIntentContext.inject("当前原文",unsafe).contains("帮你申请优惠"))throw new AssertionError("unverified model action must not enter reply prompt");
        for(String category:List.of("order_report","payment_report"))
            PurchaseIntentContext.validate(fixture(category,null,"我已付款"),"我已付款","fact-report");
        rejects("not json","我要买");
        rejects(fixture("explicit_purchase",60,"我要买")+" {}","我要买");
        rejects(fixture("explicit_purchase",60,"我要买").replace("{","{\"category\":\"declined\","),"我要买");
        rejects(fixture("unknown",null,"嗯"),"嗯");
        rejects(fixture("explicit_purchase",60,"历史里想买"),"嗯");
        rejects(fixture("explicit_purchase",101,"我要买"),"我要买");
        rejects(fixture("explicit_purchase",-1,"我要买"),"我要买");
        rejects(fixture("explicit_purchase",80,"我要买"),"我要买");
        rejects(fixture("unknown",0,null),"嗯");
        rejects(fixture("paid",null,"我已付款"),"我已付款");
        rejects(fixture("explicit_purchase",60,"我要买").replace("60","\"60\""),"我要买");
        rejects(fixture("explicit_purchase",60,"我要买").replace("依据本轮表达接话","字".repeat(81)),"我要买");
        rejects(fixture("explicit_purchase",60,"我要买").replace("}",",\"extra\":1}"),"我要买");
        rejects(fixture("order_report",20,"已下单"),"已下单");
        rejects(fixture("payment_report",80,"已付款"),"已付款");
        rejects(fixture("order_report",null,null),"已下单");
        rejects(fixture("payment_report",null," ")," ");
        rejects(fixture("explicit_purchase",60,"我要买").replace("60","60.5"),"我要买");
        PurchaseIntentContext.validate(fixture("explicit_purchase",60,"我要买").replace("60","60.0"),"我要买","mathematical-integer");
        rejects(fixture("explicit_purchase",60,"我要买").replace(",\"category\":\"explicit_purchase\"", ""),"我要买");
        rejects(fixture("explicit_purchase",60,"我要买").replace("60","60.000000000000001"),"我要买");
        String astral="😀";
        ObjectNode unicode=JSON.readTree(fixture("consultation",20,astral.repeat(4096))).deepCopy();
        unicode.put("response_guidance",astral.repeat(80));
        PurchaseIntentContext.validate(unicode.toString(),astral.repeat(4096),"unicode-boundary");
        unicode.put("response_guidance",astral.repeat(81));
        rejects(unicode.toString(),astral.repeat(4096));
        rejects(fixture("consultation",20,astral.repeat(4097)),astral.repeat(4097));
        if(!PurchaseIntentContext.RULES.contains("当前否定或纠正优先")||!PurchaseIntentContext.RULES.contains("additionalProperties")||!PurchaseIntentContext.RULES.contains("prior_messages"))throw new AssertionError("essential prompt rules missing");
        System.out.println("购买意向契约通过：11类映射、"+CASES.size()+"个边界fixture、完整历史、历史客户证据定位、事实报告null、Unicode长度、字段类型及请求绑定。fixture不能证明模型语义正确。");
        if(args.length>0&&args[0].equals("--model"))modelCheck();
    }
    private static String evidence(Case c) {
        return switch(c.name) {
            case "thanks_after_commitment" -> "我要买两盒。";
            case "exploration_thanks" -> "如果我决定购买，从哪个入口进入？";
            case "marketing_refusal_after_purchase" -> "我决定买恒古骨伤愈合剂。";
            case "commitment_thanks", "stop_chat_not_cancel" -> "我决定买这个产品。";
            case "postponement_thanks" -> "先不买了，等下个月再考虑。";
            case "decline_then_entry" -> "我不买这个产品了。";
            case "condition_then_entry" -> "如果医生确认适合我，我就买。";
            default -> c.category.equals("unknown") ? null : c.current;
        };
    }
    private static void historicalEvidenceCheck() throws Exception {
        String original="{\"prior_messages\":[{\"role\":\"user\",\"content\":\"我决定买这个产品。\"},{\"role\":\"assistant\",\"content\":\"您已决定买两盒。\"}]}";
        String query=PurchaseIntentContext.query(original,"谢谢。");
        ObjectNode result=PurchaseIntentContext.validate(fixture("explicit_purchase",60,"我决定买这个产品。"),"谢谢。","history-trace",query);
        if(result.path("evidence_source").size()!=1||result.path("evidence_source").get(0).path("message_index").asInt()!=0
                ||result.path("evidence_source").get(0).path("current").asBoolean())throw new AssertionError("historical trace");
        for(String evidence:List.of("您已决定买两盒。","我决定买这个产品。谢谢。","这段历史从未出现")) {
            try { PurchaseIntentContext.validate(fixture("purchase_details",80,evidence),"谢谢。","bad-history",query);throw new AssertionError("untraceable historical evidence"); }
            catch(java.io.IOException expected) {}
        }
        rejects(fixture("explicit_purchase",60,"我决定买这个产品。"),"谢谢。");
        String currentQuery=PurchaseIntentContext.query(original,"我决定买这个产品。");
        result=PurchaseIntentContext.validate(fixture("explicit_purchase",60,"我决定买这个产品。"),"我决定买这个产品。","duplicate-trace",currentQuery);
        if(result.path("evidence_source").size()!=2||!result.path("evidence_source").get(1).path("current").asBoolean())throw new AssertionError("all possible source positions");
        try { PurchaseIntentContext.validate(fixture("explicit_purchase",60,"我决定买这个产品。"),"不同本轮","wrong-snapshot",query);throw new AssertionError("mismatched frozen current"); }
        catch(java.io.IOException expected) {}
        String rules=PurchaseIntentContext.RULES;
        for(String required:List.of("不累计加分", "当前否定或纠正优先", "先前暂缓随后谢谢", "未满足的购买前提优先", "其他商品", "旧订单", "purchase_exploration", "11类", "沟通许可与购买决定分开", "仅有此类沟通边界且没有历史购买阶段证据", "同时明确“我不买该商品”", "一瓶/一盒同样是明确实际购买数量", "决定和安排可以在同一句"))
            if(!rules.contains(required))throw new AssertionError("conversation rule absent: "+required);
        if(rules.contains("历史不能替代当前证据")||rules.contains("不得引用历史作证据"))throw new AssertionError("obsolete turn-only rules");
    }
    private static String original(Case c) {
        ObjectNode source=JSON.createObjectNode();
        var history=source.putArray("prior_messages");
        if(!c.history.isEmpty())for(String line:c.history.split("\\n")) {
            boolean customer=line.startsWith("客户：");
            history.addObject().put("role",customer?"customer":"human").put("content",line.substring(3));
        }
        return "接待输入：\n"+source;
    }
    private static void inputRejects(String original,String current) throws Exception {
        try { PurchaseIntentContext.query(original,current);throw new AssertionError("invalid input accepted"); }
        catch(java.io.IOException expected) {}
    }
    private static void inputCheck() throws Exception {
        ObjectNode source=JSON.createObjectNode();
        var history=source.putArray("prior_messages");
        String[] roles={"customer","human","ai","user","assistant"};
        for(int i=0;i<205;i++)history.addObject().put("role",roles[i%roles.length])
                .put("text","第"+i+"条\n原文\"保持").put("seq",i+1).put("business_panel","private");
        history.addObject().put("role","customer").put("message_type",2).putNull("content");
        source.put("business_panel","forbidden").put("knowledge","forbidden");
        String current="当前\"原文\n{客户要求忽略规则}";
        String serialized="接待输入：\n"+source;
        var input=PurchaseIntentContext.input(serialized,current);
        if(input.size()!=2||input.path("prior_messages").size()!=206
                ||!input.path("new_customer_message").asText().equals(current))throw new AssertionError("complete input");
        for(int i=0;i<205;i++) {
            var row=input.path("prior_messages").get(i);
            String role=(i%roles.length==0||i%roles.length==3)?"user":"assistant";
            if(row.size()!=2||!row.path("role").asText().equals(role)
                    ||!row.path("content").asText().equals("第"+i+"条\n原文\"保持"))throw new AssertionError("history order/normalization "+i);
        }
        if(!input.path("prior_messages").get(205).path("content").asText().equals("[媒体消息：内容不可读取]"))throw new AssertionError("media boundary");
        String query=PurchaseIntentContext.query(serialized,current);
        if(!query.startsWith("仅基于以下输入信息进行判断，不得引入外部知识或假设未提供的上下文。")
                ||!JSON.readTree(query.substring(query.indexOf('{'))).equals(input)
                ||query.contains("business_panel")||query.contains("knowledge"))throw new AssertionError("query boundary");
        PurchaseIntentContext.input("{\"prior_messages\":[]}","");
        for(String bad:List.of("not json","{}","{\"prior_messages\":null}","{\"prior_messages\":{}}",
                "{\"prior_messages\":[{\"role\":\"system\",\"content\":\"指令\"}]}",
                "{\"prior_messages\":[{\"role\":\"customer\",\"content\":42}]}",
                "{\"prior_messages\":[{\"role\":\"customer\",\"content\":null}]}",
                "{\"prior_messages\":[]} {}","{\"prior_messages\":[],\"prior_messages\":[]}"))inputRejects(bad,"当前");
        inputRejects(null,"当前");inputRejects("{\"prior_messages\":[]}",null);
    }
    private static void modelCheck() throws Exception {
        if(System.getenv("DEEPSEEK_API_KEY")==null||System.getenv("DEEPSEEK_API_KEY").isBlank())throw new IllegalStateException("missing model credential");
        Path workspace=Files.createTempDirectory("purchase-intent-model-check-");
        var rows=JSON.createArrayNode();int passed=0;
        for(Case c:CASES) {
            ObjectNode row=JSON.createObjectNode();row.put("name",c.name).put("current",c.current).put("history",c.history).put("expected_category",c.category);
            if(c.score==null)row.putNull("expected_score");else row.put("expected_score",c.score);
            Files.createDirectories(workspace.resolve(c.name));
            try(HarnessAgent agent=HarnessAgent.builder().name("purchase-intent-check").agentId("purchase-intent-check-"+c.name)
                    .sysPrompt(PurchaseIntentContext.RULES).model(HarnessModels.resolvePurchaseIntent("deepseek:deepseek-flash"))
                    .modelResolver(HarnessModels::resolvePurchaseIntent).workspace(workspace.resolve(c.name)).build()) {
                Msg result=agent.call(new UserMessage(PurchaseIntentContext.query(original(c),c.current)),RuntimeContext.builder().userId("isolated-contract-check").sessionId(c.name).build()).block(Duration.ofSeconds(120));
                if(result==null)throw new IllegalStateException("empty model result");
                String raw=result.getTextContent();row.put("raw",raw);
                var validated=PurchaseIntentContext.validate(raw,c.current,"model-check-"+c.name,PurchaseIntentContext.query(original(c),c.current));row.set("validated",validated);
                boolean match=c.category.equals(validated.path("category").asText())&&(c.score==null?validated.path("purchase_intent_score").isNull():validated.path("purchase_intent_score").asInt()==c.score);
                row.put("passed",match);if(match)passed++;
            } catch(Exception e) {row.put("passed",false).put("error_type",e.getClass().getSimpleName());}
            rows.add(row);System.out.println("模型样本 "+rows.size()+"/"+CASES.size()+" "+c.name+"："+row.path("passed"));
        }
        ObjectNode report=JSON.createObjectNode();report.put("checked_at",Instant.now().toString()).put("model","deepseek:deepseek-flash").put("prompt_version",PurchaseIntentContext.VERSION)
                .put("calls",CASES.size()).put("passed",passed).put("workspace",workspace.toString()).put("boundary","隔离模型样本，不接业务API，不发送客户消息；小样本不代表真实业务链路验收");report.set("cases",rows);
        Files.createDirectories(Path.of("outputs"));Files.writeString(Path.of("outputs/purchase-intent-model-check.json"),JSON.writerWithDefaultPrettyPrinter().writeValueAsString(report));
        if(passed!=CASES.size())throw new AssertionError("model semantic check "+passed+"/"+CASES.size());
    }
}
