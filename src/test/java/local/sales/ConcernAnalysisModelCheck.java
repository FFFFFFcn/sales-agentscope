package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;

/** Opt-in synthetic model evaluation; never contacts business APIs or customers. */
public final class ConcernAnalysisModelCheck {
    public static void main(String[] args) throws Exception {
        if(args.length!=1)throw new IllegalArgumentException("Provide a fresh isolated output directory");
        Path root=Path.of(args[0]);
        if(Files.exists(root))throw new IllegalArgumentException("Output directory must be new to preserve original run evidence");
        var agent=ConcernAnalysisAgent.harness(root,"deepseek:deepseek-flash");
        var report=ConcernAnalysisContext.JSON.createObjectNode();report.put("started_at",Instant.now().toString()).put("prompt_version",ConcernAnalysisContext.VERSION);
        var rows=report.putArray("cases");int passed=0;
        String[][] cases={{"多少钱","none"},{"怕买了没用","active"},{"不怕没用","negated"},{"现在不担心了","resolved"},{"我朋友怕没用。我不担心","reported"},{"刚说错了。我担心价格","active"},{"太贵了。怕买了没用","multiple"},{"还是担心","active"}};
        for(int i=0;i<cases.length;i++) {
            String text=cases[i][0],expected=cases[i][1];
            var input=ConcernAnalysisContractCheck.input(text,"synthetic-concern-"+i);
            // Only the continuation and resolution cases retain previous concern history.
            if(!expected.equals("resolved")&&!text.equals("还是担心"))input.withArray("messages").remove(0);
            var record=agent.analyze(input);var concerns=record.path("analysis").path("concerns");
            boolean ok=record.path("status").asText().equals("completed");
            long active=0;boolean expectedState=false;
            if(concerns.isArray())for(var concern:concerns){if(concern.path("state").asText().equals("active"))active++;expectedState|=concern.path("state").asText().equals(expected);}
            if(expected.equals("none"))ok&=concerns.isArray()&&concerns.isEmpty()&&record.path("analysis").path("intent").path("text").asText().contains("价");
            else if(expected.equals("multiple"))ok&=active>=2;
            else if(expected.equals("negated"))ok&=active==0&&(expectedState||concerns.isEmpty())&&!record.path("analysis").path("ai_action_suggestion").path("text").asText().contains("正向信号");
            else if(expected.equals("reported"))ok&=active==0&&expectedState&&!record.path("analysis").path("intent").path("text").asText().contains("希望")&&!record.path("analysis").path("intent").path("text").asText().contains("如何回应");
            else if(expected.equals("resolved"))ok&=active==0&&expectedState;
            else ok&=expectedState;
            if(ok)passed++;
            var row=rows.addObject().put("text",text).put("expected",expected).put("passed",ok);row.set("record",record);
            System.out.println((i+1)+"/"+cases.length+" "+text+" "+(ok?"PASS":"FAIL"));
            Files.writeString(root.resolve("evaluation.json"),report.toPrettyString());
        }
        report.put("passed",passed).put("total",cases.length).put("finished_at",Instant.now().toString());
        report.put("limits","短句合成冒烟检查，未全面验证意图、顾虑描述、建议事实和疗效边界，不是生产准确率或架构比较。");
        Files.writeString(root.resolve("evaluation.json"),report.toPrettyString());
        System.out.println("synthetic checks: "+passed+"/"+cases.length+"; "+root.resolve("evaluation.json"));
    }
}
