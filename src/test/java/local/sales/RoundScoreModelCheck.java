package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;

/** Synthetic, isolated semantic evidence. No business API or customer delivery. */
public final class RoundScoreModelCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object...pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    public static void main(String[] args)throws Exception {
        Path workspace=Files.createTempDirectory("round-score-model-");
        var results=JSON.createArrayNode();int passed=0;
        try {
            RoundScoreAgent agent=RoundScoreAgent.harness(workspace,"deepseek:deepseek-flash");
            String[][] cases={{"多少钱","61"},{"怎么吃","21"},{"这个确实适合我","41"},{"我妈想买","0"},{"我没说要买","0"},{"多少钱？算了这次不买","0"}};
            ObjectNode previous=obj();
            for(int i=0;i<cases.length+2;i++) {
                String text=i<cases.length?cases[i][0]:i==cases.length?"多少钱":"我要买";
                String expected=i<cases.length?cases[i][1]:i==cases.length?"61":"71";
                ObjectNode binding=obj("scope","synthetic","customer_id","synthetic","profile_id","synthetic-profile","target_id","synthetic-target","target_hash","synthetic-hash","conversation_id","synthetic-conversation","original_request_id","synthetic-"+i);
                ObjectNode current=obj("message_key","synthetic-message-"+i,"seq",i+1,"role","customer","text",text);
                ObjectNode input=obj("binding",binding,"messages",JSON.createArrayNode().add(current),"current_message",current,
                        "orders",JSON.createArrayNode(),"target",obj("products",JSON.createArrayNode()),"waits",JSON.createArrayNode(),"now","2026-10-14T00:00:00Z",
                        "previous_ledger",i>=cases.length?previous:obj(),"rule_version",RoundScoreContext.RULE_VERSION,"prompt_version",RoundScoreContext.VERSION,"workflow_version",RoundScoreContext.WORKFLOW_VERSION);
                input.put("input_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(input)));
                ObjectNode row=obj("text",text,"expected_score",expected,"input",input);
                try {
                    String raw=agent.run(input);row.put("raw",raw);
                    ObjectNode analysis=RoundScoreContext.validate(raw,input);row.set("analysis",analysis);
                    ObjectNode result=RoundScoreCalculator.calculate(input.path("previous_ledger"),analysis,input,"synthetic-"+i);row.set("result",result);
                    if(i==0||i>=cases.length)previous=(ObjectNode)result.path("ledger").deepCopy();
                    boolean ok=result.path("current_round_score").decimalValue().compareTo(new java.math.BigDecimal(expected))==0;
                    row.put("passed",ok);if(ok)passed++;
                }catch(Exception failure){row.put("passed",false).put("error",failure.toString());}
                results.add(row);
            }
            ObjectNode report=obj("synthetic_only",true,"business_api_called",false,"customer_message_sent",false,"passed",passed,"total",results.size(),"cases",results);
            Path output=Path.of("outputs/round-score-model-check.json");Files.createDirectories(output.getParent());Files.writeString(output,report.toPrettyString());
            System.out.println("独立合成模型检查："+passed+"/"+results.size()+"；证据："+output.toAbsolutePath());
            if(passed!=results.size())throw new AssertionError("semantic checks have failures; original raw outputs retained");
        }finally{try(var paths=Files.walk(workspace)){for(Path p:paths.sorted(Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}}
    }
}
