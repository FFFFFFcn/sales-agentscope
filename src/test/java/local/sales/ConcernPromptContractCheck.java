package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** Offline prompt fixtures verify structure and provenance, not model accuracy. */
public final class ConcernPromptContractCheck {
    private static void verifyClosedSchemaObjects(JsonNode node) {
        if(node.isObject()) {
            if(node.path("type").asText().equals("object")
                    &&(!node.path("additionalProperties").isBoolean()||node.path("additionalProperties").asBoolean()))
                throw new AssertionError("schema object allows additional properties: "+node);
            node.elements().forEachRemaining(ConcernPromptContractCheck::verifyClosedSchemaObjects);
        } else if(node.isArray())node.forEach(ConcernPromptContractCheck::verifyClosedSchemaObjects);
    }
    public static void main(String[] args) throws Exception {
        JsonNode schema=ConcernAnalysisContext.JSON.readTree(ConcernPrompt.SCHEMA);
        verifyClosedSchemaObjects(schema);
        String pattern=schema.path("$defs").path("text4096").path("pattern").asText();
        if(!pattern.equals("\\S")||!java.util.regex.Pattern.compile(pattern).matcher("x").find()
                ||java.util.regex.Pattern.compile(pattern).matcher(" ").find())
            throw new AssertionError("schema non-whitespace regex escaping incorrect: "+pattern);
        var examples=ConcernAnalysisContext.examples();
        if(examples.size()<26)throw new AssertionError("missing approved boundary examples: "+examples.size());
        boolean historicalOnly=false, resolved=false, negated=false, reported=false, multi=false, noInformation=false;
        for(JsonNode example:examples) {
            if(!(example.path("input") instanceof ObjectNode input)||!example.path("output").isObject())
                throw new AssertionError("example must contain complete input/output: "+example);
            ConcernAnalysisAgent.validateInput(input);
            var output=ConcernAnalysisContext.validate(example.path("output").toString(),input);
            String current=input.path("current_message").path("message_key").asText();
            multi|=output.path("concerns").size()>1;
            noInformation|=output.path("intent").isNull()&&output.path("concerns").isEmpty()&&output.path("ai_action_suggestion").isNull();
            for(JsonNode concern:output.path("concerns")) {
                String state=concern.path("state").asText();
                resolved|=state.equals("resolved");negated|=state.equals("negated");reported|=state.equals("reported");
                boolean hasCurrent=false;
                for(JsonNode evidence:concern.path("evidence"))hasCurrent|=evidence.path("message_key").asText().equals(current);
                historicalOnly|=state.equals("active")&&!hasCurrent;
            }
        }
        if(!historicalOnly||!resolved||!negated||!reported||!multi||!noInformation)
            throw new AssertionError("examples lack required historical/state/multiple/insufficient-information boundaries");
        ObjectNode input=ConcernAnalysisContractCheck.input("几天能到？","query-contract");
        String query=ConcernAnalysisContext.query(input);
        if(!query.contains("仅基于以下输入信息进行判断，不得引入外部知识或假设未提供的上下文")
                ||!query.contains(input.toString())||!query.contains("当前")||!query.contains("历史"))
            throw new AssertionError("dedicated query must retain complete input and explicit context boundary");
        if(!ConcernAnalysisContext.VERSION.equals("concern-joint-v4")
                ||!ConcernAnalysisContext.RULES.contains("additionalProperties")
                ||!ConcernAnalysisContext.RULES.contains("JSON Schema"))
            throw new AssertionError("prompt version or strict schema missing");
        if(args.length==1) {
            var directory=java.nio.file.Path.of(args[0]);java.nio.file.Files.createDirectories(directory);
            java.nio.file.Files.writeString(directory.resolve("concern-system-prompt.txt"),ConcernAnalysisContext.RULES);
            java.nio.file.Files.writeString(directory.resolve("concern-schema.json"),schema.toPrettyString());
            java.nio.file.Files.writeString(directory.resolve("concern-examples.json"),examples.toPrettyString());
            java.nio.file.Files.writeString(directory.resolve("concern-query.txt"),query);
        }
        System.out.println("Concern prompt offline checks passed: "+examples.size()+" complete examples, valid evidence, history-only active, all states, full query input. This does not measure model accuracy.");
    }
}
