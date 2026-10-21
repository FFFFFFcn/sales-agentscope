package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;

/** Explicit isolated invocation; no message send, business write or historical backfill. */
public final class ConcernAnalysisCli {
    public static void main(String[] args) throws Exception {
        if(args.length!=2) throw new IllegalArgumentException("Usage: ConcernAnalysisCli input.json isolated-output-directory");
        ObjectNode input=(ObjectNode)ConcernAnalysisContext.JSON.readTree(Files.readString(Path.of(args[0])));
        ConcernAnalysisAgent.validateInput(input);
        var agent=ConcernAnalysisAgent.harness(Path.of(args[1]),"deepseek:deepseek-flash");
        ObjectNode record=agent.analyze(input);
        System.out.println(record.toPrettyString());
        if(!record.path("status").asText().equals("completed")) throw new IllegalStateException("concern_analysis_not_completed");
    }
}
