package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.UserMessage;
import io.agentscope.core.state.JsonFileAgentStateStore;
import io.agentscope.harness.agent.HarnessAgent;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Comparator;

/** Real-model semantics over synthetic inputs only; never calls the business API or delivers a message. */
public final class RoundScoreOrderReportModelCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object...pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    private static ObjectNode input(String text,JsonNode ledger,ArrayNode history,int index){
        ObjectNode current=obj("message_key","synthetic-order-report-"+index,"seq",index+2,"role","customer","text",text);
        ArrayNode messages=history.deepCopy();messages.add(current);
        return obj("binding",obj("scope","synthetic-only","customer_id","synthetic","profile_id","synthetic-profile","target_id","synthetic-target",
                        "target_hash","synthetic-hash","conversation_id","synthetic-conversation"),
                "messages",messages,"current_message",current,"previous_ledger",ledger,
                "orders",JSON.createArrayNode(),"waits",JSON.createArrayNode(),"now","2026-10-19T00:00:00Z",
                "target",obj("repurchase_target_id","synthetic-target","cycle_product_id","synthetic-product","products",new JsonNode[]{obj("product_id","synthetic-product","name","测试商品甲")}),
                "rule_version",RoundScoreContext.RULE_VERSION,"prompt_version",RoundScoreContext.VERSION,"workflow_version",RoundScoreContext.WORKFLOW_VERSION);
    }
    private static ArrayNode history(){return JSON.createArrayNode().add(obj("message_key","synthetic-assistant","seq",1,"role","assistant","text","这里是本次测试商品甲的购买入口，您可以从这里下单。"));}
    private static ObjectNode run(RoundScoreAgent agent,String text,JsonNode ledger,ArrayNode history,int index,boolean lv5,String score)throws Exception{
        ObjectNode input=input(text,ledger,history,index);
        input.withObject("binding").put("original_request_id","synthetic-order-report-"+index);
        input.put("input_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(input)));
        ObjectNode row=obj("text",text,"expected_lv5",lv5,"input",input);
        if(score!=null)row.put("expected_score",score);
        try{
            String raw=agent.run(input);row.put("raw",raw);
            ObjectNode analysis=RoundScoreContext.validate(raw,input);row.set("analysis",analysis);
            ObjectNode result=RoundScoreCalculator.calculate(ledger,analysis,input,"synthetic-order-report-"+index);row.set("result",result);
            boolean ok=result.path("current_stage").asText().equals("LV5")==lv5;
            if(score!=null)ok&=result.path("current_round_score").decimalValue().compareTo(new java.math.BigDecimal(score))==0;
            row.put("passed",ok);
        }catch(Exception failure){row.put("passed",false).put("error",failure.toString());}
        System.out.println((row.path("passed").asBoolean()?"PASS ":"FAIL ")+index+" "+text);
        return row;
    }
    public static void main(String[] args)throws Exception{
        Path workspace=Files.createTempDirectory("round-score-order-report-model-");
        ArrayNode rows=JSON.createArrayNode();
        try{
            Path modelWorkspace=workspace.resolve("round-score-workspace");Files.createDirectories(modelWorkspace);
            RoundScoreAgent agent=new RoundScoreAgent(input->{
                try(HarnessAgent harness=HarnessAgent.builder().name("round-score-analyst").agentId("round-score-analyst")
                        .sysPrompt(RoundScoreContext.RULES).model(HarnessModels.resolve("deepseek:deepseek-flash")).modelResolver(HarnessModels::resolve)
                        .workspace(modelWorkspace).stateStore(new JsonFileAgentStateStore(workspace.resolve("agent-state"))).build()){
                    var result=harness.call(new UserMessage(input.toString()),RuntimeContext.builder().userId("synthetic-order-report")
                            .sessionId(input.path("binding").path("original_request_id").asText()).build()).block(Duration.ofMinutes(2));
                    if(result==null)throw new java.io.IOException("empty_round_score_reply");
                    return result.getTextContent();
                }
            });
            String[] positive={"我已经下单了","已经付款了","已下单，还没付款","我给妈妈下单了"};
            String[] negative={"我准备明天下单","我还没下单","刚才下单没成功","我妈自己已经下单了","上次买过你们这个商品","我买好了其他商家的商品乙","你说的‘已下单’是什么意思？","我刚下单了，但已经取消这笔订单了"};
            int index=0;
            for(String text:positive)rows.add(run(agent,text,obj(),history(),index++,true,"81"));
            for(String text:negative)rows.add(run(agent,text,obj(),history(),index++,false,null));
            JsonNode ledger=obj();ArrayNode history=history();
            String[][] sequence={{"多少钱","61"},{"我已经下单了","81"},{"已经付款了","81"},{"刚才说错了，其实还没下单，价格我已经知道了","61"}};
            for(String[] step:sequence){
                ObjectNode row=run(agent,step[0],ledger,history,index++,new java.math.BigDecimal(step[1]).compareTo(new java.math.BigDecimal("81"))>=0,step[1]);rows.add(row);
                if(row.path("result").path("ledger").isObject())ledger=row.path("result").path("ledger").deepCopy();
                history.add(row.path("input").path("current_message").deepCopy());
            }
            int passed=0;for(JsonNode row:rows)if(row.path("passed").asBoolean())passed++;
            ObjectNode report=obj("synthetic_only",true,"business_api_called",false,"customer_message_sent",false,"prompt_version",RoundScoreContext.VERSION,"rule_version",RoundScoreContext.RULE_VERSION,"passed",passed,"total",rows.size(),"cases",rows);
            Path output=Path.of("outputs/round-score-order-report-model-check.json");Files.createDirectories(output.getParent());Files.writeString(output,report.toPrettyString());
            System.out.println("Synthetic order-report semantics: "+passed+"/"+rows.size()+"; "+output.toAbsolutePath());
            if(passed!=rows.size())throw new AssertionError("semantic failures; original raw outputs retained");
        }finally{try(var paths=Files.walk(workspace)){for(Path p:paths.sorted(Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}}
    }
}
