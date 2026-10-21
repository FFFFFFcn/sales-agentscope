package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.UserMessage;
import io.agentscope.harness.agent.HarnessAgent;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.channels.FileChannel;
import java.nio.channels.OverlappingFileLockException;
import java.nio.file.StandardOpenOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.Set;

/** Independent journal: no customer sends or business writes. Failed replay requires the turn's retry budget. */
final class ConcernAnalysisAgent {
    interface Runner { String run(ObjectNode input) throws Exception; }
    private final Path journal;
    private final Runner runner;
    private final String modelId;
    ConcernAnalysisAgent(Path journal,Runner runner) throws IOException {
        this(journal,runner,null);
    }
    private ConcernAnalysisAgent(Path journal,Runner runner,String modelId) throws IOException {
        this.journal=journal.toAbsolutePath(); this.runner=runner; this.modelId=modelId; Files.createDirectories(this.journal);
    }
    static ConcernAnalysisAgent harness(Path root,String model) throws IOException {
        Path workspace=root.resolve("concern-workspace"); Files.createDirectories(workspace);
        return new ConcernAnalysisAgent(root.resolve("concern-results"),input -> {
            try(HarnessAgent agent=HarnessAgent.builder().name("concern-analyst").agentId("concern-analyst")
                    .sysPrompt(ConcernAnalysisContext.RULES).model(HarnessModels.resolveConcern(model)).modelResolver(HarnessModels::resolveConcern).workspace(workspace).build()) {
                JsonNode binding=input.path("binding");
                String identity=identity(binding,"scope","customer_id","conversation_id","request_id");
                var context=RuntimeContext.builder().userId("concern-"+hash(identity)).sessionId("concern-"+hash(identity)).build();
                var reply=agent.call(new UserMessage(ConcernAnalysisContext.query(input)),context).block(Duration.ofMinutes(2));
                if(reply==null) throw new IOException("empty_concern_reply");
                return reply.getTextContent();
            }
        },model);
    }
    ObjectNode analyze(ObjectNode supplied) throws IOException {
        return analyze(supplied,null);
    }
    ObjectNode analyze(ObjectNode supplied,JsonNode executionBinding) throws IOException {
        return analyze(supplied,executionBinding,false);
    }
    ObjectNode analyze(ObjectNode supplied,JsonNode executionBinding,boolean retryFailed) throws IOException {
        ObjectNode input=supplied.deepCopy(); validateInput(input);
        JsonNode frozenExecution=executionBinding==null?null:executionBinding.deepCopy();
        JsonNode binding=input.path("binding");
        String requestKey=hash(identity(binding,"scope","customer_id","request_id"));
        // Keep only one active model invocation per original request across instances and processes.
        // Independent requests own different journal files and may run concurrently.
        try(var channel=FileChannel.open(journal.resolve(requestKey+".lock"),StandardOpenOption.CREATE,StandardOpenOption.WRITE)) {
            try(var lease=channel.tryLock()) {
                if(lease==null)throw new IOException("concern_request_busy");
                return analyzeLocked(input,frozenExecution,retryFailed);
            } catch(OverlappingFileLockException busy) {throw new IOException("concern_request_busy",busy);}
        }
    }
    private ObjectNode analyzeLocked(ObjectNode supplied,JsonNode executionBinding,boolean retryFailed) throws IOException {
        ObjectNode input=supplied.deepCopy(); validateInput(input);
        JsonNode binding=input.path("binding");
        Path file=journal.resolve(hash(identity(binding,"scope","customer_id","request_id"))+".json");
        ObjectNode prior=null;
        if(Files.exists(file)) {
            ObjectNode saved=(ObjectNode)ConcernAnalysisContext.JSON.readTree(Files.readString(file));
            if(!FullSalesAnalysisPayload.sameValue(saved.path("input"),input)) throw new IOException("concern_request_binding_conflict");
            if(executionBinding!=null && !FullSalesAnalysisPayload.sameValue(executionBinding,saved.path("execution_binding")))throw new IOException("concern_execution_binding_conflict");
            if(!retryFailed||!saved.path("status").asText().equals("failed"))return saved.deepCopy();
            prior=saved;
        }
        ObjectNode record=ConcernAnalysisContext.JSON.createObjectNode(); record.set("input",input);record.put("status","running");
        if(prior!=null) {
            var attempts=record.putArray("failed_attempts");
            if(prior.path("failed_attempts").isArray())attempts.addAll((com.fasterxml.jackson.databind.node.ArrayNode)prior.path("failed_attempts"));
            ObjectNode failed=prior.deepCopy();failed.remove("failed_attempts");attempts.add(failed);
        }
        record.put("prompt_version",ConcernAnalysisContext.VERSION);
        record.put("input_hash",hash(RoundScoreAgent.canonical(input)));
        record.put("query",ConcernAnalysisContext.query(input));
        if(executionBinding!=null)record.set("execution_binding",executionBinding.deepCopy());
        ObjectNode config=record.putObject("model_configuration");
        if(modelId==null)config.put("source","injected_runner");
        else config.put("source","harness").put("model",modelId).put("temperature",0.1).put("enable_thinking",false);
        save(file,record);
        try {
            String raw=runner.run(input.deepCopy()); record.put("raw",raw);
            ObjectNode analysis=ConcernAnalysisContext.validate(raw,input);
            if(executionBinding!=null)analysis.set("execution_binding",executionBinding.deepCopy());
            record.set("analysis",analysis);record.put("status","completed").put("persistence_status","local_only")
                    .put("business_writeback_status","not_attempted");
        } catch(Exception failure) {
            record.put("status","failed").put("error",failure.getClass().getSimpleName()+": "+failure.getMessage());
        }
        save(file,record);
        return (ObjectNode)ConcernAnalysisContext.JSON.readTree(Files.readString(file));
    }
    static void validateInput(ObjectNode input) throws IOException {
        ConcernAnalysisContext.fields(input,"binding","messages","current_message","business_materials");
        JsonNode binding=input.path("binding");
        ConcernAnalysisContext.fields(binding,"scope","customer_id","profile_id","conversation_id","request_id","message_key","seq","profile_version");
        for(String key:new String[]{"scope","customer_id","profile_id","conversation_id","request_id","message_key"}) ConcernAnalysisContext.string(binding.path(key),512);
        if(!binding.path("seq").isIntegralNumber() || !binding.path("seq").canConvertToLong() || binding.path("seq").asLong()<1
                || !binding.path("profile_version").isIntegralNumber() || !binding.path("profile_version").canConvertToLong() || binding.path("profile_version").asLong()<0)
            throw new IOException("invalid_concern_binding_version");
        if(!input.path("messages").isArray() || input.path("messages").isEmpty() || !input.path("business_materials").isObject()) throw new IOException("invalid_concern_input");
        Set<String> keys=new HashSet<>();long previous=0;
        for(JsonNode message:input.path("messages")) {
            ConcernAnalysisContext.fields(message,"message_key","seq","role","text");
            ConcernAnalysisContext.string(message.path("message_key"),512); ConcernAnalysisContext.string(message.path("text"),100000);
            if(!keys.add(message.path("message_key").asText()) || !message.path("seq").isIntegralNumber() || !message.path("seq").canConvertToLong() || message.path("seq").asLong()<=previous
                    || !Set.of("customer","assistant").contains(message.path("role").asText())) throw new IOException("invalid_concern_history");
            previous=message.path("seq").asLong();
        }
        JsonNode current=input.path("current_message"),last=input.path("messages").get(input.path("messages").size()-1);
        if(!current.equals(last) || !current.path("role").asText().equals("customer") || !current.path("message_key").equals(binding.path("message_key"))
                || current.path("seq").asLong()!=binding.path("seq").asLong()) throw new IOException("stale_concern_message");
        for(var it=input.path("business_materials").fields();it.hasNext();) {
            var entry=it.next();ConcernAnalysisContext.string(ConcernAnalysisContext.JSON.getNodeFactory().textNode(entry.getKey()),128);
            ConcernAnalysisContext.string(entry.getValue(),100000);
        }
    }
    private static String identity(JsonNode binding,String...keys) {
        var parts=ConcernAnalysisContext.JSON.createArrayNode();
        for(String key:keys)parts.add(binding.path(key).asText());
        return parts.toString();
    }
    private static String hash(String text) {
        try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(java.nio.charset.StandardCharsets.UTF_8)));}
        catch(java.security.NoSuchAlgorithmException impossible){throw new IllegalStateException(impossible);}
    }
    private void save(Path target,ObjectNode record) throws IOException {
        Path temp=Files.createTempFile(journal,"concern-",".tmp");
        try {Files.writeString(temp,record.toPrettyString());Files.move(temp,target,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);}
        finally {Files.deleteIfExists(temp);}
    }
}
