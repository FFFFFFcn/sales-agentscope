package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.AgentResultEvent;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.Collections;
import java.util.HexFormat;
import java.util.IdentityHashMap;
import java.util.Set;

/** Full local business diagnostics. A logging failure must not replace the analysis failure. */
final class EmotionDiagnostics {
    static final String VERSION="emotion-diagnostics-v1";
    private static final ObjectMapper JSON=new ObjectMapper();
    private final Path path;
    private final String owner,conversation,request,secret;
    private final long started=System.nanoTime();
    private String stage="initialization";
    private long stageStarted=started;

    EmotionDiagnostics(Path directory,String owner,String conversation,String request,String secret) {
        this.owner=owner;this.conversation=conversation;this.request=request;this.secret=secret;
        try {
            String binding=JSON.writeValueAsString(new String[]{owner,conversation,request});
            path=directory.resolve(HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(binding.getBytes(StandardCharsets.UTF_8)))+".jsonl");
        } catch(Exception impossible) {throw new IllegalStateException(impossible);}
    }

    Path path(){return path;}
    String stage(){return stage;}
    private static ObjectNode obj(Object... pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}

    synchronized void next(String next,ObjectNode details) {
        if(!stage.equals("initialization"))emit("stage_completed",obj("duration_ms",(System.nanoTime()-stageStarted)/1_000_000));
        stage=next;stageStarted=System.nanoTime();emit("stage_started",details);
    }
    synchronized void completed(ObjectNode details) {
        emit("stage_completed",obj("duration_ms",(System.nanoTime()-stageStarted)/1_000_000));
        emit("completed",details);
    }
    synchronized ObjectNode failed(Throwable error) {
        ObjectNode failure=exception(error);failure.put("stage",stage);
        emit("failed",failure);return failure;
    }

    synchronized void sdk(AgentEvent event) {
        ObjectNode details=obj("type",event.getType().name(),"event_id",event.getId(),"source",event.getSource());
        for(String method:new String[]{"getDelta","getData","getModelName","getState","getError","getException"}) {
            try {Object value=event.getClass().getMethod(method).invoke(event);
                if(value instanceof Throwable failure)details.set(method,exception(failure));
                else if(value!=null)details.put(method,value.toString());
            }catch(ReflectiveOperationException ignored){}
        }
        if(event instanceof AgentResultEvent result&&result.getResult()!=null) {
            details.put("result_text",result.getResult().getTextContent());
            details.set("usage",JSON.valueToTree(result.getResult().getUsage()));
            if(result.getResult().getGenerateReason()!=null)details.put("generate_reason",result.getResult().getGenerateReason().name());
        }
        emit("sdk_event",details);
    }

    private void emit(String event,ObjectNode details) {
        ObjectNode row=obj("version",VERSION,"at",Instant.now().toString(),"owner",owner,"conversation_id",conversation,
                "request_id",request,"event",event,"stage",stage,"elapsed_ms",(System.nanoTime()-started)/1_000_000,"details",details);
        try {
            Files.createDirectories(path.getParent());
            if(!Files.exists(path))Files.createFile(path);
            try{Files.setPosixFilePermissions(path,PosixFilePermissions.fromString("rw-------"));}catch(UnsupportedOperationException ignored){}
            String serialized=JSON.writeValueAsString(row);
            // Keep customer text and model output intact; credentials are never a business diagnostic.
            if(secret!=null&&!secret.isBlank())serialized=serialized.replace(secret,"[CREDENTIAL]");
            serialized=serialized.replaceAll("(?i)\\bsk-[a-z0-9_-]{8,}","[CREDENTIAL]");
            Files.writeString(path,serialized+"\n",StandardCharsets.UTF_8,StandardOpenOption.APPEND);
        }catch(Exception loggingFailure){System.err.println("Emotion diagnostic write failed: "+loggingFailure.getClass().getSimpleName());}
    }

    static ObjectNode exception(Throwable error) {
        StringWriter stack=new StringWriter();error.printStackTrace(new PrintWriter(stack));
        ArrayNode causes=JSON.createArrayNode();Set<Throwable> seen=Collections.newSetFromMap(new IdentityHashMap<>());
        for(Throwable cause=error;cause!=null&&seen.add(cause);cause=cause.getCause())causes.add(obj("type",cause.getClass().getName(),"message",cause.getMessage()));
        return obj("error_type",error.getClass().getName(),"message",error.getMessage(),"causes",causes,"stack_trace",stack.toString());
    }
}
