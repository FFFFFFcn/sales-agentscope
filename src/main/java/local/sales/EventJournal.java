package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.AgentResultEvent;
import io.agentscope.core.event.ModelCallEndEvent;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.LinkedHashMap;
import java.util.HashSet;
import java.util.function.Consumer;

/** Append-only local projections of observed SDK events, scoped by customer/request. */
final class EventJournal {
    private static final ObjectMapper JSON = new ObjectMapper();
    private final String secret;
    private final EventJournalStorage storage;
    private volatile java.util.function.Consumer<ObjectNode> observer = row -> {};

    void observe(java.util.function.Consumer<ObjectNode> observer) { this.observer = observer; }

    EventJournal(Path directory, String secret) throws IOException {
        this.secret = secret;
        Files.createDirectories(directory);
        storage=new EventJournalStorage(directory);
    }

    private static ObjectNode obj(Object... pairs) {
        ObjectNode result = JSON.createObjectNode();
        for (int i = 0; i < pairs.length; i += 2) result.set((String) pairs[i], JSON.valueToTree(pairs[i + 1]));
        return result;
    }

    String sanitize(String text) {
        if (text == null) return null;
        String safe = secret == null || secret.isBlank() ? text : text.replace(secret, "[REDACTED]");
        return safe.replaceAll("(?i)\\bsk-[a-z0-9_-]{8,}", "[REDACTED]");
    }

    private synchronized ObjectNode append(String cid, String conversation, String request,
                                           String source, String type, String eventId, String created,
                                           String replyId, String blockId, String toolId, String agentSource,
                                           ObjectNode payload) {
        if (!cid.matches("[A-Za-z0-9_-]{1,128}")) throw new IllegalArgumentException("invalid_customer_id");
        ObjectNode row = obj("seq", storage.lastSeq(cid) + 1L, "id", eventId, "created_at", created,
                "observed_at", Instant.now().toString(), "source", source, "type", type,
                "request_id", request, "customer_id", cid, "conversation_id", conversation,
                "reply_id", replyId, "block_id", blockId, "tool_call_id", toolId,
                "agent_source", agentSource, "payload", payload);
        try {
            // Redact all stored string fields, including nested tool results.
            row = (ObjectNode) JSON.readTree(sanitize(JSON.writeValueAsString(row)));
        } catch (IOException failure) { throw new UncheckedIOException(failure); }
        storage.append(cid,row);
        observer.accept(row);
        return row;
    }

    ObjectNode host(String cid, String conversation, String request, String type, ObjectNode payload) {
        return append(cid, conversation, request, "host", type, UUID.randomUUID().toString(), Instant.now().toString(),
                null, null, null, null, payload);
    }

    synchronized boolean hasDiseaseOperation(String cid, String conversation, String request) {
        boolean[] found={false};
        storage.scan(cid,(e,body)->{
            found[0]=e.conversation().equals(conversation)&&e.request().equals(request)&&disease(e.type());
            return !found[0];
        });return found[0];
    }

    synchronized String latestDiseaseOperation(String cid, String conversation) {
        String[] latest={""};
        storage.scan(cid,(e,body)->{if(e.conversation().equals(conversation)&&disease(e.type()))latest[0]=e.request();return true;});
        return latest[0];
    }

    synchronized void forEachRequestEvent(String cid,String conversation,String request,Consumer<ObjectNode> consumer) {
        storage.scan(cid,(e,body)->{if(e.conversation().equals(conversation)&&e.request().equals(request))consumer.accept(body.get());return true;});
    }

    synchronized void python(String cid, String conversation, String request, String eventId, String created,
                             String type, String agent, ObjectNode payload) {
        if(storage.containsId(cid,eventId))return;
        append(cid,conversation,request,"python",type,eventId,created,null,null,null,agent,payload);
    }

    private static Object getter(AgentEvent event, String method) {
        try { return event.getClass().getMethod(method).invoke(event); }
        catch (ReflectiveOperationException absent) { return null; }
    }
    private static String stringGetter(AgentEvent event, String method) {
        Object value = getter(event, method);
        return value == null ? null : value.toString();
    }

    void sdk(String cid, String conversation, String request, AgentEvent event) {
        String type = event.getType().name();
        String replyId = stringGetter(event, "getReplyId");
        ObjectNode payload = obj();
        for (String[] mapping : List.of(new String[]{"getToolCallName", "tool_name"},
                new String[]{"getModelName", "model_name"}, new String[]{"getState", "state"},
                new String[]{"getMediaType", "media_type"})) {
            String value = stringGetter(event, mapping[0]);
            if (value != null) payload.put(mapping[1], value);
        }
        String delta = stringGetter(event, "getDelta");
        if (delta != null) {
            payload.put("character_count", delta.length());
            if (type.equals("THINKING_BLOCK_DELTA")) payload.put("summary", "收到推理进度更新");
            else if (type.equals("TEXT_BLOCK_DELTA") || type.equals("TOOL_CALL_DELTA") || type.equals("TOOL_RESULT_TEXT_DELTA")) {
                payload.put("delta", delta.length() > 8192 ? delta.substring(0, 8192) : delta);
                if (delta.length() > 8192) payload.put("truncated", true);
            }
        }
        String data = stringGetter(event, "getData");
        if (data != null) payload.put("encoded_character_count", data.length());
        if (event instanceof ModelCallEndEvent end) payload.set("usage", JSON.valueToTree(end.getUsage()));
        if (event instanceof AgentResultEvent result && result.getResult() != null) {
            var msg = result.getResult();
            replyId = msg.getId();
            String text = msg.getTextContent();
            payload.put("message_id", msg.getId());
            payload.put("result_text", text.length() > 8192 ? text.substring(0, 8192) : text);
            payload.put("character_count", text.length());
            if (text.length() > 8192) payload.put("truncated", true);
            payload.set("usage", JSON.valueToTree(msg.getUsage()));
            if (msg.getGenerateReason() != null) payload.put("generate_reason", msg.getGenerateReason().name());
        }
        if (type.equals("CUSTOM")) {
            String name = stringGetter(event, "getName");
            if (name != null) payload.put("name", name);
            payload.put("summary", "自定义事件");
        }
        append(cid, conversation, request, "harness", type, event.getId(), event.getCreatedAt(),
                replyId, stringGetter(event, "getBlockId"),
                stringGetter(event, "getToolCallId"), event.getSource(), payload);
    }

    synchronized ObjectNode page(String cid, String conversation, String request, long after, int limit, JsonNode jobs) {
        List<ObjectNode> items=new ArrayList<>();
        Map<String,Long> counts=new HashMap<>();
        Map<String,ObjectNode> manual=new LinkedHashMap<>();
        long[] totals={0,0};String[] firstObserved={null};
        int pageLimit=Math.max(0,Math.min(500,limit));
        storage.scan(cid,(e,body)->{
            if(!e.conversation().equals(conversation))return true;
            if(firstObserved[0]==null)firstObserved[0]=e.observed();
            counts.merge(e.request(),1L,Long::sum);
            if(disease(e.type()))manual.computeIfAbsent(e.request(),rid->obj("request_id",rid,"created_at",e.created(),
                    "completed_at",e.created(),"phase",e.type().equals("DISEASE_SAVE_FAILED")?"failed":"completed","through_seq",0));
            if(request.isEmpty()||e.request().equals(request)) {
                totals[0]++;
                if(e.seq()>after){totals[1]++;if(items.size()<pageLimit)items.add(body.get());}
            }
            return true;
        });
        List<ObjectNode> requests=new ArrayList<>();var requestIds=new HashSet<String>();
        for(JsonNode job:jobs) {
            String rid=job.path("request_id").asText();requestIds.add(rid);
            requests.add(obj("request_id",rid,"created_at",job.path("created_at"),"completed_at",job.path("completed_at"),
                    "phase",job.path("phase"),"through_seq",job.path("through_seq"),"event_count",counts.getOrDefault(rid,0L)));
        }
        // Manual operations have journal identities, not synthetic Agent jobs.
        for(var e:manual.entrySet()) {
            if(requestIds.contains(e.getKey()))continue;
            e.getValue().put("event_count",counts.getOrDefault(e.getKey(),0L));requests.add(e.getValue());
        }
        requests.sort((a,b)->b.path("created_at").asText().compareTo(a.path("created_at").asText()));
        return obj("customer_id",cid,"conversation_id",conversation,"request_id",request,
                "items",items,"requests",requests,"next_after_seq",items.isEmpty()?after:items.getLast().path("seq").asLong(),
                "has_more",totals[1]>items.size(),"total",totals[0],"history_available_from",firstObserved[0]);
    }
    private static boolean disease(String type){return List.of("DISEASE_SAVE_COMPLETED","DISEASE_SAVE_FAILED").contains(type);}
}
