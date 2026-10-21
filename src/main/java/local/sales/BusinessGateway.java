package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Business-only read adapter. Credentials and upstream access stay on the server. */
public final class BusinessGateway {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String DEFAULT_BASE = "https://ai-dev.xcjk.com";
    /** One full transport stack per process keeps the first real cause without flooding the log. */
    private static final java.util.concurrent.atomic.AtomicBoolean FIRST_TRANSPORT_FAILURE =
            new java.util.concurrent.atomic.AtomicBoolean(true);
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5))
            .followRedirects(HttpClient.Redirect.NEVER).build();
    private final String base;
    private final JsonNode credentials;
    private final String suppliedToken;
    private volatile String token;
    private volatile Instant tokenExpiry = Instant.EPOCH;
    private volatile JsonNode verifiedEmployee;
    private volatile String verifiedEmployeeToken;
    private final ThreadLocal<Map<String, JsonNode>> batchReads = new ThreadLocal<>();
    private final Map<String, JsonNode> customerCreatedAt = new java.util.concurrent.ConcurrentHashMap<>();
    private final Map<String, String> conversations = new java.util.concurrent.ConcurrentHashMap<>();
    private final Map<String, String> entryScenarios = new java.util.concurrent.ConcurrentHashMap<>();
    private final Path receiptsPath;

    public static final class GatewayException extends RuntimeException {
        public final int status;
        public final String validationRequestId;
        public GatewayException(int status, String message) { this(status,message,null); }
        GatewayException(int status,String message,String validationRequestId) { super(message);this.status=status;this.validationRequestId=validationRequestId; }
    }

    public BusinessGateway() { this(Path.of(System.getenv().getOrDefault("SALES_BUSINESS_AUTH_CONFIG", ".secrets/business-auth.json")),
            System.getenv("SALES_BUSINESS_TOKEN")); }

    BusinessGateway(Path authPath, String providedToken) { this(authPath, providedToken, Path.of(".agentscope/business-receipts.json")); }
    BusinessGateway(Path authPath, String providedToken, Path receiptPath) {
        receiptsPath = receiptPath;
        JsonNode loaded = JSON.createObjectNode();
        if (Files.exists(authPath)) {
            try { loaded = JSON.readTree(Files.readString(authPath)); }
            catch (IOException e) { throw new GatewayException(503, "业务认证配置无法读取"); }
            if (loaded == null || !loaded.isObject()) throw new GatewayException(503, "业务认证配置格式无效");
        }
        credentials = loaded;
        base = loaded.path("base_url").asText(DEFAULT_BASE).replaceAll("/+$", "");
        URI uri;
        try { uri = URI.create(base); } catch (IllegalArgumentException e) { throw new GatewayException(503, "业务地址无效"); }
        boolean local = Set.of("localhost", "127.0.0.1", "::1").contains(uri.getHost() == null ? "" : uri.getHost());
        if ((!"https".equals(uri.getScheme()) && !(local && "http".equals(uri.getScheme())))
                || uri.getHost() == null || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null)
            throw new GatewayException(503, "业务认证需要 HTTPS 地址");
        suppliedToken = providedToken == null ? "" : providedToken.trim();
        token = suppliedToken;
    }

    private static ObjectNode obj(Object... pairs) {
        ObjectNode node = JSON.createObjectNode();
        for (int i = 0; i < pairs.length; i += 2) node.set((String) pairs[i], JSON.valueToTree(pairs[i + 1]));
        return node;
    }
    private static String text(JsonNode n, String key) { return n.path(key).asText(""); }
    private static String encode(String value) { return URLEncoder.encode(value, StandardCharsets.UTF_8).replace("+", "%20"); }
    private static JsonNode nullable(JsonNode value) { return value == null || value.isMissingNode() ? JSON.nullNode() : value; }
    private static void require(boolean valid, String message) { if (!valid) throw new GatewayException(502, message); }
    private static String required(JsonNode value, String key, int max) {
        String result = text(value, key).trim();
        if (!value.path(key).isTextual() || result.isEmpty() || result.length() > max) throw new GatewayException(400, "字段无效：" + key);
        return result;
    }
    private static String generatedReplyText(JsonNode body) {
        JsonNode value=body.path("text");
        if(!value.isTextual() || value.asText().isBlank())throw new GatewayException(400,"字段无效：text");
        return value.asText();
    }
    private int integer(Map<String, String> query, String name, int fallback, int max) {
        try { int value = Integer.parseInt(query.getOrDefault(name, String.valueOf(fallback)));
            if (value < 1 || value > max) throw new NumberFormatException(); return value;
        } catch (NumberFormatException e) { throw new GatewayException(400, "分页参数无效：" + name); }
    }

    private void checkEmployee(JsonNode employee) {
        require(employee.isObject() && !text(employee, "user_id").isEmpty() && !text(employee, "enterprise_id").isEmpty(), "业务员工身份无效");
        for (String key : List.of("user_id", "enterprise_id")) {
            String expected = credentials.path("expected_" + key).asText("");
            if (!expected.isEmpty() && !expected.equals(text(employee, key))) throw new GatewayException(403, "业务令牌所属员工或企业不匹配");
        }
    }
    private synchronized void authenticate(boolean refresh, String rejected) {
        if (!suppliedToken.isEmpty()) { token = suppliedToken; return; }
        if (refresh && rejected != null && !rejected.equals(token) && Instant.now().isBefore(tokenExpiry)) return;
        if (!refresh && !token.isEmpty() && Instant.now().isBefore(tokenExpiry)) return;
        String account = required(credentials, "account_name", 128);
        String password = required(credentials, "password", 1024);
        if (text(credentials, "expected_user_id").isEmpty() || text(credentials, "expected_enterprise_id").isEmpty())
            throw new GatewayException(503, "业务自动登录缺少预期员工和企业编号");
        JsonNode login = request("POST", "/auth/login", Map.of(), obj("account_name", account, "password", password), null);
        require(login.isObject() && login.path("token_type").asText().equalsIgnoreCase("bearer")
                && login.path("expires_in").isIntegralNumber() && login.path("expires_in").asLong() > 0, "业务登录令牌响应无效");
        String next = text(login, "access_token");
        require(!next.isEmpty() && next.length() <= 16384 && next.chars().allMatch(c -> c >= 33 && c <= 126), "业务登录未返回有效令牌");
        checkEmployee(login.path("employee"));
        token = next;
        verifiedEmployeeToken = next;
        long ttl = login.path("expires_in").asLong();
        tokenExpiry = Instant.now().plusSeconds(Math.max(1, ttl - Math.min(30, ttl / 10)));
        verifiedEmployee = login.path("employee").deepCopy();
    }
    private JsonNode request(String method, String path, Map<String, String> query, JsonNode body, String bearer) {
        StringBuilder url = new StringBuilder(base).append(path);
        if (!query.isEmpty()) { url.append('?'); query.forEach((k,v) -> url.append(encode(k)).append('=').append(encode(v)).append('&')); }
        HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(url.toString())).timeout(Duration.ofSeconds(15)).header("Accept", "application/json");
        if (bearer != null) builder.header("Authorization", "Bearer " + bearer);
        if (body != null) builder.header("Content-Type", "application/json").method(method, HttpRequest.BodyPublishers.ofString(body.toString()));
        else builder.method(method, HttpRequest.BodyPublishers.noBody());
        HttpResponse<String> response;
        try { response = http.send(builder.build(), HttpResponse.BodyHandlers.ofString()); }
        catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new GatewayException(503, "业务接口请求已中断"); }
        catch (IOException | IllegalArgumentException e) {
            Throwable root = e;
            while (root.getCause() != null && root.getCause() != root) root = root.getCause();
            Runtime memory = Runtime.getRuntime();
            System.err.println("Business gateway transport failure: " + e.getClass().getSimpleName()
                    + "; cause=" + root.getClass().getSimpleName()
                    + "; heap=" + (memory.totalMemory() - memory.freeMemory()) / 1048576 + "M/" + memory.maxMemory() / 1048576 + "M");
            // A heap-exhausted class initializer leaves TLS permanently broken in this process,
            // so the first failure must carry its complete stack even though later ones are summarised.
            if (FIRST_TRANSPORT_FAILURE.compareAndSet(true, false)) e.printStackTrace(System.err);
            throw new GatewayException(503, body == null ? "业务接口暂不可读" : "业务写入结果不确定，请核对原请求");
        }
        int status = response.statusCode();
        if (status >= 300) throw new GatewayException(status >= 400 && status <= 599 ? status : 502,
                status == 401 || status == 403 ? "业务接口认证被拒绝" : status == 429 ? "业务接口请求过于频繁，请稍后重试" : "业务接口返回 HTTP " + status);
        try {
            JsonNode envelope = JSON.readTree(response.body());
            require(envelope != null && envelope.isObject() && envelope.path("code").asInt() == 200 && envelope.has("data"), "业务接口响应不符合成功契约");
            return envelope.get("data");
        } catch (IOException e) { throw new GatewayException(502, "业务接口响应无法读取"); }
    }
    /** A cache belongs only to this synchronous snapshot, never to a later request or write readback. */
    final class ReadBatch implements AutoCloseable {
        private final Map<String, JsonNode> previous;
        private ReadBatch() { previous = batchReads.get(); batchReads.set(new HashMap<>()); }
        @Override public void close() { if (previous == null) batchReads.remove(); else batchReads.set(previous); }
    }
    ReadBatch readBatch() { return new ReadBatch(); }

    private JsonNode upstream(String method, String path, Map<String, String> query, JsonNode body) {
        if (!method.equals("GET")) {
            // Mutation and its subsequent confirmation must not share snapshot reads.
            if (batchReads.get() != null) batchReads.get().clear();
            return upstreamUncached(method, path, query, body);
        }
        Map<String, JsonNode> cache = batchReads.get();
        if (cache == null) return upstreamUncached(method, path, query, body);
        authenticate(false, null);
        String key = token + "|" + path + "|" + new java.util.TreeMap<>(query);
        JsonNode cached = cache.get(key);
        if (cached != null) return cached.deepCopy();
        // Binding checks need only the newest two messages. Reuse a larger page already
        // read in this batch while preserving the upstream descending cursor contract.
        if(path.startsWith("/conversation/messages/") && query.size()==1 && query.containsKey("limit")) {
            int requested=Integer.parseInt(query.get("limit"));
            for(int limit=requested+1;limit<=100;limit++) {
                JsonNode larger=cache.get(token+"|"+path+"|"+new java.util.TreeMap<>(Map.of("limit",""+limit)));
                if(larger==null || !larger.path("items").isArray())continue;
                ObjectNode reduced=larger.deepCopy();ArrayNode items=JSON.createArrayNode();
                for(int i=0;i<Math.min(requested,larger.path("items").size());i++)items.add(larger.path("items").get(i));
                boolean more=larger.path("has_more").asBoolean()||larger.path("items").size()>requested;
                reduced.set("items",items);reduced.put("has_more",more);
                reduced.set("next_before_seq",more&&!items.isEmpty()?items.get(items.size()-1).get("seq"):JSON.nullNode());
                cache.put(key,reduced.deepCopy());return reduced;
            }
        }
        JsonNode result = upstreamUncached(method, path, query, body);
        cache.put(token + "|" + path + "|" + new java.util.TreeMap<>(query), result.deepCopy());
        return result;
    }
    private JsonNode upstreamUncached(String method, String path, Map<String, String> query, JsonNode body) {
        if (suppliedToken.isEmpty() && text(credentials, "account_name").isEmpty()) throw new GatewayException(503, "尚未配置业务服务端登录凭据或 SALES_BUSINESS_TOKEN");
        authenticate(false, null);
        String sent = token;
        try { return request(method, path, query, body, sent); }
        catch (GatewayException e) {
            if (e.status != 401 && e.status != 403) throw e;
            synchronized (this) {
                if (sent.equals(verifiedEmployeeToken)) { verifiedEmployee = null; verifiedEmployeeToken = null; }
            }
            if (e.status != 401 || !suppliedToken.isEmpty()) throw e;
            authenticate(true, sent);
            String retried = token;
            try { return request(method, path, query, body, retried); }
            catch (GatewayException second) {
                synchronized (this) {
                    if ((second.status == 401 || second.status == 403) && retried.equals(token)) {
                        verifiedEmployee = null; verifiedEmployeeToken = null;
                        if (second.status == 401) {
                            tokenExpiry = Instant.EPOCH;
                        }
                    }
                }
                throw second;
            }
        }
    }
    private JsonNode read(String path) { return upstream("GET", path, Map.of(), null); }
    private synchronized JsonNode employee() {
        authenticate(false, null);
        if (verifiedEmployee != null && token.equals(verifiedEmployeeToken)) return verifiedEmployee.deepCopy();
        JsonNode result = read("/employee/me"); checkEmployee(result);
        verifiedEmployee = result.deepCopy(); verifiedEmployeeToken = token; return result;
    }
    private String enterpriseId() { return text(employee(), "enterprise_id"); }
    private JsonNode identity() {
        JsonNode e = employee(); return obj("connection_id", Integer.toHexString(base.hashCode()), "user_id", e.get("user_id"),
                "enterprise_id", e.get("enterprise_id"), "name", e.get("name"), "source_kind", "business_api");
    }
    /** Previously authenticated identity only; fast-result reads must never wait for network I/O. */
    JsonNode cachedIdentity() {
        JsonNode employee = verifiedEmployee;
        if(employee == null || !token.equals(verifiedEmployeeToken)) return JSON.nullNode();
        return obj("connection_id", Integer.toHexString(base.hashCode()), "user_id", employee.get("user_id"),
                "enterprise_id", employee.get("enterprise_id"));
    }

    private JsonNode customer(String id) {
        JsonNode result = read("/customer/" + encode(id));
        require(result.isObject() && id.equals(text(result, "customer_id")), "业务客户详情身份不匹配");
        if (!enterpriseId().equals(text(result, "enterprise_id"))) throw new GatewayException(403, "业务客户不属于当前企业");
        return result;
    }

    public JsonNode route(String method, String path, Map<String, String> query, JsonNode body) {
        if (path.startsWith("/api/")) path = path.substring(4);
        if (query == null) query = Map.of();
        if (body == null) body = JSON.createObjectNode();
        if (path.matches("/business/customers/harness-[^/]+(?:/.*)?")) return null;
        if (method.equals("GET") && path.equals("/business/info")) return obj("base_url", base, "business_base_url", base,
                "configured", !suppliedToken.isEmpty() || !text(credentials, "account_name").isEmpty(), "source_kind", "business_api", "execution_owner", "harness", "delivery_channel", "web");
        if (method.equals("GET") && path.equals("/organization")) return obj("source", "api", "enterprise", read("/enterprise/current"), "employee", employee(), "reason", null);
        if (method.equals("GET") && path.equals("/business/identity")) {
            return identity();
        }
        if (method.equals("GET") && path.equals("/business/connections")) return obj("active", "business", "profiles", List.of(obj("id", "business", "name", "业务服务", "base_url", base,
                "has_api_key", !suppliedToken.isEmpty() || !text(credentials, "account_name").isEmpty())), "environment_override", !suppliedToken.isEmpty());
        if (method.equals("GET") && path.equals("/business/customers")) return directory(query);
        if (method.equals("GET") && path.equals("/business/demo-customers")) return demoDirectory();
        if (method.equals("POST") && path.equals("/business/demo-customers")) return createDemo(body);
        if (method.equals("GET") && path.equals("/business/demo-customers/creation-status")) return creationStatus(query.getOrDefault("request_id", ""));
        if (method.equals("GET") && path.equals("/customer-create-options")) return customerCreateOptions();
        if (path.equals("/business/knowledge")) {
            if (method.equals("GET")) return knowledge(query);
            if (method.equals("POST")) {
                employee(); JsonNode result = upstream("POST", "/knowledge-base", Map.of(), obj("type", 1, "visibility", "PERSONAL",
                        "title", required(body, "title", 128), "content", required(body, "content", 20000), "media_type", 1, "enabled", true));
                require(result.path("type").asInt() == 1 && text(result, "visibility").equals("PERSONAL")
                        && !text(result,"knowledge_id").isEmpty() && text(result,"title").equals(required(body,"title",128))
                        && text(result,"content").equals(required(body,"content",20000)), "业务话术写入回执无效");
                return obj("item", result);
            }
        }
        String[] parts = path.split("/");
        if (method.equals("DELETE") && parts.length == 4 && parts[1].equals("business") && parts[2].equals("knowledge")) {
            JsonNode e = employee(), item = read("/knowledge-base/" + encode(parts[3]));
            if (item.path("type").asInt() != 1 || !text(item,"visibility").equals("PERSONAL") || !text(item,"owner_user_id").equals(text(e,"user_id"))) throw new GatewayException(403, "只能删除本人的个人话术");
            String version = query.getOrDefault("version_no", "");
            if (!version.equals(item.path("version_no").asText())) throw new GatewayException(409, "话术版本已变化，请刷新后重试");
            JsonNode result = upstream("DELETE", "/knowledge-base/" + encode(parts[3]), Map.of("version_no", version), null);
            require(parts[3].equals(text(result,"knowledge_id")) && result.path("deleted").asBoolean(), "业务话术删除回执无效"); return result;
        }
        if (parts.length >= 4 && parts[1].equals("business") && parts[2].equals("customers")) {
            String id = parts[3];
            if (method.equals("GET") && parts.length == 5) return switch (parts[4]) {
                case "workbench-read", "panel" -> panel(id);
                case "messages" -> messages(id, query);
                case "directory-entry" -> directoryEntry(id);
                case "reception-state" -> receptionState(id);
                case "conversation" -> conversation(id);
                case "events" -> { JsonNode current=conversation(id); yield obj("customer_id",id,"conversation_id",current.get("conversation_id"),"items",List.of(),"requests",List.of(),"next_after_seq",0,"has_more",false,"total",0,"history_available_from",null,"source_kind","business_api","available",false,"reason","上游业务服务未提供操作日志接口"); }
                default -> null;
            };
            if (method.equals("GET") && parts.length == 6 && parts[4].equals("analysis") && parts[5].equals("status")) return analysisStatus(id);
            if (method.equals("PATCH") && parts.length == 5 && parts[4].equals("reception"))return changeReception(id,body);
            if (method.equals("POST") && parts.length == 5) return switch (parts[4]) {
                case "demo-customer-messages" -> sendMessage(id, body, false);
                case "human-messages", "messages" -> throw new GatewayException(501,"业务服务尚未提供真实渠道发送接口");
                case "reception" -> changeReception(id, body);
                case "target" -> changeTarget(id, body);
                case "diseases" -> addDisease(id, body);
                default -> null;
            };
            if (!method.equals("GET")) throw new GatewayException(501, "此业务操作尚未接入");
        }
        return null;
    }

    private JsonNode directory(Map<String, String> query) {
        employee(); int page = integer(query, "page", 1, Integer.MAX_VALUE), size = integer(query, "page_size", 100, 100);
        JsonNode raw = upstream("GET", "/conversation", Map.of("tab", "ALL", "page", "" + page, "page_size", "" + size), null);
        require(raw.path("items").isArray() && raw.path("total").isIntegralNumber() && raw.path("total").asLong() >= 0, "业务会话列表结构无效");
        // The summary omits created_at. Read immutable creation dates in bounded parallel batches.
        try (var pool = java.util.concurrent.Executors.newFixedThreadPool(8)) {
            List<java.util.concurrent.Future<?>> reads = new ArrayList<>();
            for(JsonNode chat:raw.path("items")) {
                String cid=text(chat.path("customer"),"customer_id");
                if(!cid.isEmpty()&&!chat.path("customer").hasNonNull("created_at")&&!customerCreatedAt.containsKey(createdAtKey(cid)))
                    reads.add(pool.submit(() -> customerCreatedAt.computeIfAbsent(createdAtKey(cid), ignored -> nullable(customer(cid).get("created_at")))));
            }
            for(var future:reads) try{future.get();}catch(InterruptedException e){Thread.currentThread().interrupt();throw new GatewayException(503,"客户列表请求已中断");}
                catch(java.util.concurrent.ExecutionException e){ if(e.getCause() instanceof GatewayException g)throw g;throw new GatewayException(503,"客户创建时间暂不可读"); }
        }
        ArrayNode items = JSON.createArrayNode(); Set<String> ids = new HashSet<>();
        for (JsonNode chat : raw.path("items")) {
            JsonNode c = chat.path("customer"), latest = chat.path("latest_message"), profile = chat.path("current_profile"); String id = text(c, "customer_id");
            require(!id.isEmpty() && ids.add(id), "业务会话列表客户编号缺失或重复");
            if (!text(chat, "conversation_id").isEmpty()) conversations.put(id, text(chat, "conversation_id"));
            JsonNode created = c.get("created_at");
            if (created == null || created.isNull()) created = customerCreatedAt.get(createdAtKey(id));
            String name = text(c, "display_name"); if (name.isEmpty()) name = text(c, "name"); if (name.isEmpty()) name = text(c, "nickname");
            items.add(obj("customer_id", id, "display_name", name.isEmpty() ? id : name, "avatar_url", c.get("avatar_url"), "created_at", created,
                    "current_stage", profile.get("stage_code"), "reception_mode", mode(chat), "unread_count", Math.max(0, chat.path("unread_count").asInt()),
                    "last_message", latest.isObject() ? obj("preview", latest.get("preview"), "sent_at", latest.get("sent_at"), "sender_type", latest.get("sender_type")) : null));
        }
        require(items.size() <= size, "业务会话列表超过分页范围");
        return obj("identity", identity(), "customers", items, "total", raw.get("total"), "page", page, "page_size", size, "source_kind", "business_api");
    }
    private String createdAtKey(String id) { return base + "|" + enterpriseId() + "|" + id; }
    private JsonNode directoryEntry(String id) {
        try (ReadBatch ignored = readBatch()) {
            JsonNode chat=conversation(id),c=customer(id),rawChat=read("/conversation/"+encode(text(chat,"conversation_id")));
            JsonNode profile=rawChat.path("current_profile");String pid=text(c,"current_profile_id");
            if(profile.isMissingNode()&&!pid.isEmpty()) {
                profile=read("/customer-profile/"+encode(pid));
                require(pid.equals(text(profile,"profile_id")) && id.equals(text(profile,"customer_id"))
                        &&enterpriseId().equals(text(profile,"enterprise_id")),"客户摘要画像归属不匹配");
            }
            // ConversationSummaryResponse supplies the exact list preview. Older adapters
            // without that field fall back to officially persisted, descending messages.
            JsonNode page=rawChat.has("latest_message")?chat:messages(id,Map.of("limit","1"));
            return obj("identity",identity(),"customer",directorySummary(id,page,obj("customer",c,"profile",profile)));
        }
    }
    /** Read reception independently of profiles, analysis, messages, and Harness state. */
    private JsonNode receptionState(String id) {
        try(ReadBatch independent=readBatch()) {
            JsonNode identity=identity(),c=customer(id);
            if(!text(c,"owner_user_id").isEmpty()&&!text(identity,"user_id").equals(text(c,"owner_user_id")))
                throw new GatewayException(403,"业务客户不属于当前员工");
            String cid=text(c,"conversation_id");
            // Older customer responses omit the fixed conversation ID. Discover it
            // from the authenticated directory rather than analysis or a cached binding.
            if(cid.isEmpty()) {
                boolean complete=false;
                for(int page=1;page<=100;page++) {
                    JsonNode listed=upstream("GET","/conversation",Map.of("tab","ALL","page",""+page,"page_size","100"),null);
                    require(listed.path("items").isArray()&&listed.path("items").size()<=100
                            &&listed.path("total").isIntegralNumber()&&listed.path("total").canConvertToLong()
                            &&listed.path("total").asLong()>=0,"业务会话列表无效");
                    for(JsonNode row:listed.path("items")) {
                        if(!id.equals(text(row.path("customer"),"customer_id")))continue;
                        String candidate=text(row,"conversation_id");
                        require(!candidate.isEmpty(),"业务客户固定会话缺失");
                        if(!cid.isEmpty()&&!cid.equals(candidate))throw new GatewayException(409,"业务客户存在多个会话，接待归属待核实");
                        cid=candidate;
                    }
                    if((long)page*100>=listed.path("total").asLong()){complete=true;break;}
                }
                if(!complete)throw new GatewayException(503,"业务会话目录尚未完整读取，接待归属待核实");
            }
            require(!cid.isEmpty(),"业务客户尚无可核验固定会话");
            JsonNode chat=read("/conversation/"+encode(cid));
            String actual=chat.has("customer")?text(chat.path("customer"),"customer_id"):text(chat,"customer_id");
            require(chat.isObject()&&cid.equals(text(chat,"conversation_id"))&&id.equals(actual)
                    &&(!chat.has("customer_id")||id.equals(text(chat,"customer_id"))),"业务会话不属于请求客户");
            if(chat.has("enterprise_id")&&!text(identity,"enterprise_id").equals(text(chat,"enterprise_id")))
                throw new GatewayException(403,"业务会话不属于当前企业");
            require(chat.path("control_version").isIntegralNumber()&&chat.path("control_version").canConvertToLong()&&chat.path("control_version").asLong()>=1
                    &&chat.path("control_version").asLong()<=9007199254740991L,"业务会话控制版本无效");
            String reception=mode(chat),name=text(c,"display_name");
            if(name.isEmpty())name=text(c,"name");if(name.isEmpty())name=text(c,"nickname");
            return obj("identity",identity,"customer",obj("customer_id",id,"display_name",name.isEmpty()?id:name,
                    "reception_mode",reception,"created_at",c.get("created_at"),"avatar_url",c.get("avatar_url"),
                    "unread_count",Math.max(0,chat.path("unread_count").asInt())),
                    "messages",obj("source_kind","business_api","customer_id",id,"conversation_id",cid,
                            "reception_mode",reception,"control_version",chat.get("control_version")));
        }
    }
    JsonNode directorySummary(String id, JsonNode page, JsonNode panel) {
        JsonNode c=panel.path("customer"), profile=panel.path("profile");
        JsonNode latest = page.path("items").isEmpty() ? JSON.nullNode() : page.path("items").get(page.path("items").size() - 1);
        String name = text(c, "display_name"); if (name.isEmpty()) name = text(c, "name"); if (name.isEmpty()) name = text(c, "nickname");
        JsonNode rawChat = read("/conversation/" + encode(text(page,"conversation_id")));
        int sender = text(latest,"role").equals("customer") ? 1 : text(latest,"role").equals("human") ? 2 : 3;
        JsonNode preview=rawChat.has("latest_message")?rawChat.get("latest_message"):
                latest.isObject()?obj("preview",latest.get("content"),"sent_at",latest.get("sent_at"),"sender_type",sender):JSON.nullNode();
        return obj("customer_id", id, "display_name", name.isEmpty() ? id : name,
                "avatar_url", c.get("avatar_url"), "created_at", c.get("created_at"), "current_stage", profile.get("stage_code"),
                "reception_mode", page.get("reception_mode"), "unread_count", Math.max(0,rawChat.path("unread_count").asInt()),
                "last_message",preview.isObject()?obj("preview",preview.get("preview"),"sent_at",preview.get("sent_at"),"sender_type",preview.get("sender_type")):null);
    }
    /** The assembled snapshot is optimistic: recheck its boundaries with independent GETs. */
    JsonNode snapshotBoundary(String id) {
        JsonNode customer=customer(id),conversation=conversation(id);String pid=text(customer,"current_profile_id");
        return obj("customer",customer,"conversation",conversation,"profile",pid.isEmpty()?JSON.nullNode():read("/customer-profile/"+encode(pid)));
    }
    void verifySnapshotBoundary(String id,JsonNode boundary) {
        JsonNode beforeCustomer=boundary.path("customer"),beforeProfile=boundary.path("profile"),beforeConversation=boundary.path("conversation");
        String pid=text(beforeCustomer,"current_profile_id");
        try(ReadBatch independent=readBatch()) {
            JsonNode afterCustomer=customer(id),afterConversation=conversation(id);
            for(String field:List.of("customer_id","enterprise_id","conversation_id","current_profile_id","current_repurchase_target_id"))
                if(!nullable(beforeCustomer.get(field)).equals(nullable(afterCustomer.get(field))))
                    throw new GatewayException(409,"读取期间客户归属或画像已变化，请重新读取");
            for(String field:List.of("customer_id","enterprise_id","conversation_id","customer_profile_id","reception_mode","control_version","last_message_seq"))
                if(!nullable(beforeConversation.get(field)).equals(nullable(afterConversation.get(field))))
                    throw new GatewayException(409,"读取期间会话版本或消息水位已变化，请重新读取");
            if(!pid.isEmpty()) {
                JsonNode afterProfile=read("/customer-profile/"+encode(pid));
                for(String field:List.of("profile_id","customer_id","enterprise_id","version_no","ended_at","repurchase_target_id"))
                    if(!nullable(beforeProfile.get(field)).equals(nullable(afterProfile.get(field))))
                        throw new GatewayException(409,"读取期间画像版本已变化，请重新读取");
            }
        }
    }
    private static String mode(JsonNode chat) {
        String mode = text(chat, "reception_mode");
        if (List.of("AUTO", "AI", "ai").contains(mode)) return "ai";
        if (List.of("HUMAN", "human").contains(mode)) return "human";
        throw new GatewayException(502, "业务会话接待模式无效");
    }
    private JsonNode conversation(String id) {
        JsonNode c = customer(id); String cid = text(c, "conversation_id");
        if (cid.isEmpty()) {
            JsonNode dynamic = read("/customer/" + encode(id) + "/realtime-dynamics");
            cid = text(dynamic.path("sync_context"), "conversation_id");
        }
        if (cid.isEmpty()) cid = conversations.getOrDefault(id, "");
        if (cid.isEmpty()) {
            for (int page = 1; page <= 100 && cid.isEmpty(); page++) {
                JsonNode raw = upstream("GET", "/conversation", Map.of("tab", "ALL", "page", "" + page, "page_size", "100"), null);
                require(raw.path("items").isArray() && raw.path("total").isIntegralNumber(), "业务会话列表无效");
                for (JsonNode row : raw.path("items")) if (id.equals(text(row.path("customer"), "customer_id"))) { cid = text(row, "conversation_id"); break; }
                if ((long) page * 100 >= raw.path("total").asLong()) break;
            }
        }
        require(!cid.isEmpty(), "业务客户尚无可核验固定会话");
        JsonNode raw = read("/conversation/" + encode(cid));
        String actual = raw.has("customer") ? text(raw.path("customer"), "customer_id") : text(raw, "customer_id");
        require(cid.equals(text(raw, "conversation_id")) && id.equals(actual), "业务会话不属于请求客户");
        require(raw.path("control_version").isIntegralNumber() && raw.path("control_version").asLong() >= 1
                && raw.path("last_message_seq").isIntegralNumber() && raw.path("last_message_seq").asLong() >= 0, "业务会话控制版本或序号无效");
        conversations.put(id, cid);
        return obj("conversation_id", cid, "customer_id", id, "enterprise_id", enterpriseId(), "customer_profile_id", c.get("current_profile_id"),
                "entry_scenario",entryScenario(c,cid),
                "reception_mode", mode(raw), "control_version", raw.get("control_version"), "last_message_seq", raw.get("last_message_seq"));
    }

    private static String normalizedEntryScenario(String scene) {
        return switch(scene) {
            case "new", "FIRST_CONSULTATION" -> "new";
            case "repurchase", "HISTORICAL_REPURCHASE" -> "repurchase";
            case "outside_cycle", "OUT_OF_CYCLE" -> "outside_cycle";
            default -> "";
        };
    }

    /** Entry routing uses an authenticated customer field or an exact durable creation receipt. */
    private String entryScenario(JsonNode customer,String conversation) {
        String remote=normalizedEntryScenario(text(customer,"initial_scene"));
        if(!remote.isEmpty())return remote;
        String id=text(customer,"customer_id"),enterprise=enterpriseId();
        String cacheKey=base+"|"+enterprise+"|"+id+"|"+conversation;
        return entryScenarios.computeIfAbsent(cacheKey,ignored->{
            String prefix=base+"|"+enterprise+"|create|",found="";
            var records=receiptStore().fields();
            while(records.hasNext()) {
                var row=records.next();JsonNode entry=row.getValue(),receipt=entry.path("receipt");
                if(!row.getKey().startsWith(prefix)||!id.equals(text(receipt,"customer_id"))
                        ||!conversation.equals(text(receipt,"conversation_id")))continue;
                String scene=normalizedEntryScenario(text(entry.path("payload"),"initial_scene"));
                if(scene.isEmpty())scene=normalizedEntryScenario(text(entry.path("body"),"scenario"));
                if(scene.isEmpty())continue;
                if(!found.isEmpty()&&!found.equals(scene))throw new GatewayException(409,"客户创建场景记录不一致，入口待核实");
                found=scene;
            }
            return found;
        });
    }
    private JsonNode messages(String id, Map<String, String> query) {
        ObjectNode result = (ObjectNode) conversation(id); String cid = text(result, "conversation_id");
        result.put("is_demo",customer(id).path("is_demo").asBoolean(false));
        result.put("delivery_channel","web");
        int limit = integer(query, "limit", 50, 100); Map<String, String> params = new HashMap<>(Map.of("limit", "" + limit));
        long before = Long.MAX_VALUE;
        if (query.containsKey("before_seq")) {
            try { before = Long.parseLong(query.get("before_seq")); if (before < 1 || before > result.path("last_message_seq").asLong()) throw new NumberFormatException(); }
            catch (NumberFormatException e) { throw new GatewayException(400, "消息分页游标无效"); }
            params.put("before_seq", "" + before);
        }
        JsonNode raw = upstream("GET", "/conversation/messages/" + encode(cid), params, null);
        require(raw.path("items").isArray() && raw.path("has_more").isBoolean(), "业务消息分页结构无效");
        ObjectNode messageReceipts=receiptStore();
        List<JsonNode> items = new ArrayList<>(); long previous = Long.MAX_VALUE; Set<String> ids = new HashSet<>();
        for (JsonNode row : raw.path("items")) {
            long seq = row.path("seq").asLong(-1); int sender = row.path("sender_type").asInt(), type = row.path("message_type").asInt();
            require(cid.equals(text(row, "conversation_id")) && !text(row, "message_id").isEmpty() && ids.add(text(row, "message_id"))
                    && row.path("seq").isIntegralNumber() && seq > 0 && seq < previous && seq < before && seq <= result.path("last_message_seq").asLong()
                    && sender >= 1 && sender <= 3 && type >= 1 && type <= 5 && row.path("content").isObject(), "业务消息身份、序号或内容无效");
            previous = seq;
            if (type == 1) require(row.path("content").path("text").isTextual() && !text(row.path("content"), "text").isBlank(), "业务文本消息正文无效");
            else require(!text(row.path("content"), "resource_id").isEmpty(), "业务媒体消息缺少资源编号");
            items.add(obj("seq", seq, "message_id", row.get("message_id"), "message_key", recoveredMessageKey(id,cid,row,messageReceipts),
                    "role", sender == 1 ? "customer" : sender == 2 ? "human" : "ai", "content", type == 1 ? row.path("content").get("text") : null,
                    "message_type", type, "resource_id", type == 1 ? null : row.path("content").get("resource_id"), "sent_at", row.get("sent_at"),
                    "status", sender == 1 ? "received" : "delivered", "customer_profile_id", row.get("customer_profile_id"), "sender_user_id", row.get("sender_user_id"),
                    "repurchase_target_id", row.get("repurchase_target_id"), "ingest_type", row.get("ingest_type"), "created_at", row.get("created_at")));
        }
        Collections.reverse(items);
        if (raw.path("has_more").asBoolean()) require(raw.path("next_before_seq").isIntegralNumber() && raw.path("next_before_seq").asLong() > 0, "业务消息分页缺少游标");
        result.set("items", JSON.valueToTree(items)); result.set("local_visible", JSON.createArrayNode()); result.put("source_kind", "business_api");
        result.set("has_more", raw.get("has_more")); result.set("next_before_seq", nullable(raw.get("next_before_seq")));
        ObjectNode latest = null;
        for (JsonNode row : items) if (text(row, "role").equals("customer")) latest = obj("through_message_key", row.path("message_key").isTextual() ? row.get("message_key") : row.get("message_id"), "through_message_seq", row.get("seq"));
        result.set("latest_customer_message", nullable(latest)); return result;
    }
    /** Recover only an officially receipted key when upstream history omits it. */
    private JsonNode recoveredMessageKey(String id,String conversation,JsonNode row,JsonNode store) {
        if(row.path("message_key").isTextual()&&!text(row,"message_key").isBlank())return row.path("message_key");
        for(JsonNode record:store) {
            JsonNode payload=record.path("payload"),receipt=record.path("upstream_receipt");
            if(!id.equals(text(payload,"customer_id")) || !enterpriseId().equals(text(payload,"enterprise_id"))
                    || !conversation.equals(text(record,"conversation_id")) || !conversation.equals(text(receipt,"conversation_id"))
                    || !text(row,"message_id").equals(text(receipt,"message_id")) || !receipt.path("seq").isIntegralNumber()
                    || receipt.path("seq").asLong()!=row.path("seq").asLong()
                    || payload.path("sender_type").asInt()!=row.path("sender_type").asInt()
                    || payload.path("message_type").asInt()!=row.path("message_type").asInt()
                    || !payload.path("content").equals(row.path("content"))
                    || !nullable(payload.get("customer_profile_id")).equals(nullable(row.get("customer_profile_id")))
                    || text(payload,"message_key").isBlank())continue;
            return payload.path("message_key");
        }
        return JSON.nullNode();
    }

    /** Saved analysis may still cover the latest customer after this round's verified AI reply. */
    private JsonNode customerAnalysisBinding(String id,JsonNode profile,JsonNode dynamics,JsonNode target) {
        return customerAnalysisBinding(id,profile,dynamics,target,false);
    }

    /** A saved concern follows customer evidence; reception changes and sales replies do not resolve it. */
    private JsonNode customerAnalysisBinding(String id,JsonNode profile,JsonNode dynamics,JsonNode target,boolean concernOnly) {
        if(!profile.isObject() || !dynamics.isObject()
                || !Set.of("READY","STALE").contains(text(dynamics,"analysis_status")))return JSON.nullNode();
        JsonNode active=conversation(id),sync=dynamics.path("sync_context");
        String conversation=text(active,"conversation_id"),pid=text(profile,"profile_id");
        if(!pid.equals(text(active,"customer_profile_id")) || !pid.equals(text(sync,"profile_id"))
                || !conversation.equals(text(sync,"conversation_id")))return JSON.nullNode();
        ObjectNode store=receiptStore();String prefix=base+"|"+enterpriseId()+"|full-sales-analysis|"+id+"|";
        var entries=store.fields();
        while(entries.hasNext()) {
            var entry=entries.next();JsonNode record=entry.getValue(),payload=record.path("payload"),receipt=record.path("upstream_receipt");
            String request=text(record,"request_id"),key=text(record,"through_message_key");long through=record.path("through_message_seq").asLong(-1);
            if(!entry.getKey().startsWith(prefix) || !text(record,"persistence_status").equals("saved")
                    || !id.equals(text(record,"customer_id")) || !pid.equals(text(record,"profile_id"))
                    || !pid.equals(text(receipt,"profile_id")) || !conversation.equals(text(record,"conversation_id"))
                    || !request.equals(text(receipt,"request_id")) || request.isBlank() || key.isBlank() || through<1
                    || !text(record,"target_id").equals(text(target,"repurchase_target_id"))
                    || text(record,"target_hash").isBlank() || !text(record,"target_hash").equals(hash(RoundScoreAgent.canonical(target)))
                    || !FullSalesAnalysisPayload.sameValue(profile.path("version_no"),receipt.path("profile_version"))
                    || !FullSalesAnalysisPayload.sameValue(sync.path("profile_version"),receipt.path("profile_version"))
                    || !FullSalesAnalysisPayload.sameValue(sync.path("analysis_revision"),receipt.path("analysis_revision"))
                    || !concernOnly && !FullSalesAnalysisPayload.sameValue(active.path("control_version"),payload.path("context").path("control_version")))continue;
            boolean matches=true;
            for(String field:FullSalesAnalysisPayload.READBACK_FIELDS)
                if(!FullSalesAnalysisPayload.sameValue(dynamics.path(field),payload.path("analysis").path(field)))matches=false;
            for(String field:new String[]{"initial_stage","current_stage"})
                if(!dynamics.path(field).equals(payload.path("stage_assessment").path(field)))matches=false;
            long latest=active.path("last_message_seq").asLong(-1);
            if(!matches || latest<through || !concernOnly && latest>through+1)continue;
            JsonNode original=null,reply=null;
            if(concernOnly) {
                original=latestCustomerMessage(id,latest);
                if(original==null || original.path("seq").asLong()!=through || !key.equals(text(original,"message_key")))continue;
            } else {
                JsonNode page=messages(id,Map.of("limit","2"));
                for(JsonNode row:page.path("items")) {
                    if(row.path("seq").asLong()==through && text(row,"role").equals("customer") && key.equals(text(row,"message_key")))original=row;
                    if(row.path("seq").asLong()==through+1)reply=row;
                }
                if(page.path("last_message_seq").asLong()!=latest)continue;
            }
            if(original==null)continue;
            JsonNode customerRecord=store.path(receiptKey("web-1-"+text(employee(),"user_id"),id+"|"+request));
            if(!text(customerRecord.path("payload"),"message_key").equals(key)
                    || !text(customerRecord.path("upstream_receipt"),"message_id").equals(text(original,"message_id"))
                    || customerRecord.path("upstream_receipt").path("seq").asLong()!=through
                    || !text(customerRecord.path("payload").path("content"),"text").equals(text(original,"content")))continue;
            if(!concernOnly && latest==through+1) {
                String scope=hash(Integer.toHexString(base.hashCode())+"|"+enterpriseId()+"|"+text(employee(),"user_id")+"|"+id+"|"+conversation);
                String client="harness-reply-"+hash(scope+"|"+request);
                JsonNode sent=store.path(receiptKey("web-3-"+text(employee(),"user_id"),id+"|"+client));
                if(reply==null || !text(reply,"role").equals("ai") || !text(sent.path("receipt"),"status").equals("visible")
                        || !conversation.equals(text(sent,"conversation_id"))
                        || !conversation.equals(text(sent.path("receipt"),"conversation_id"))
                        || !text(sent.path("receipt"),"message_id").equals(text(reply,"message_id"))
                        || sent.path("receipt").path("seq").asLong()!=latest
                        || !text(sent.path("upstream_receipt"),"message_id").equals(text(reply,"message_id"))
                        || sent.path("upstream_receipt").path("seq").asLong()!=latest
                        || !text(sent.path("payload"),"message_key").equals(text(reply,"message_key"))
                        || !id.equals(text(sent.path("payload"),"customer_id"))
                        || !text(sent.path("payload").path("content"),"text").equals(text(payload.path("analysis"),"recommended_script"))
                        || !text(reply,"content").equals(text(payload.path("analysis"),"recommended_script"))
                        || !text(sync,"through_message_key").equals(text(reply,"message_key")))continue;
            } else if(!concernOnly && (!text(dynamics,"analysis_status").equals("READY") || !key.equals(text(sync,"through_message_key"))))continue;
            // Detect concurrent reception/message changes during the independent history read.
            JsonNode after=conversation(id);
            if(!pid.equals(text(after,"customer_profile_id")) || !conversation.equals(text(after,"conversation_id"))
                    || after.path("last_message_seq").asLong()!=latest
                    || !after.path("control_version").equals(active.path("control_version")))continue;
            return obj("status","current","customer_id",id,"request_id",request,"profile_id",pid,"conversation_id",conversation,
                    "through_message_key",key,"through_message_seq",through,"analysis_revision",receipt.path("analysis_revision"));
        }
        return JSON.nullNode();
    }

    private JsonNode latestCustomerMessage(String id,long latest) {
        Map<String,String> query=Map.of("limit","100");
        long before=Long.MAX_VALUE;
        for(int pageNumber=0;pageNumber<100;pageNumber++) {
            JsonNode page=messages(id,query);
            if(page.path("last_message_seq").asLong()!=latest)return null;
            JsonNode found=null;
            for(JsonNode row:page.path("items"))if(text(row,"role").equals("customer"))found=row;
            if(found!=null)return found;
            if(!page.path("has_more").asBoolean())return null;
            long next=page.path("next_before_seq").asLong(-1);
            if(next<1 || next>=before)return null;
            before=next;query=Map.of("limit","100","before_seq",Long.toString(next));
        }
        return null;
    }

    private JsonNode knowledge(Map<String, String> query) {
        employee(); String type = query.getOrDefault("type", ""); if (!Set.of("1", "2").contains(type)) throw new GatewayException(400, "知识类型必须为 1 或 2");
        String visibility = query.get("visibility"); if (visibility != null && !Set.of("PERSONAL", "ENTERPRISE").contains(visibility)) throw new GatewayException(400, "知识可见范围无效");
        int page = integer(query, "page", 1, Integer.MAX_VALUE), size = integer(query, "page_size", 100, 100);
        Map<String, String> params = new HashMap<>(Map.of("type", type, "page", "" + page, "page_size", "" + size)); if (visibility != null) params.put("visibility", visibility);
        JsonNode raw = upstream("GET", "/knowledge-base", params, null);
        require(raw.path("items").isArray() && raw.path("total").isIntegralNumber(), "业务知识库结构无效");
        ArrayNode rows = JSON.createArrayNode();
        for (JsonNode row : raw.path("items")) {
            require(row.path("type").asInt() == Integer.parseInt(type) && row.path("enabled").isBoolean() && row.path("enabled").asBoolean()
                    && row.path("knowledge_id").isTextual() && row.path("title").isTextual(), "业务知识条目无效");
            ObjectNode projected = JSON.createObjectNode();
            for (String field : List.of("knowledge_id", "type", "title", "content", "media_type", "file_url", "file_url_expires_at", "script_type_name", "stage_code", "visibility", "owner_user_id", "version_no", "updated_at")) projected.set(field, nullable(row.get(field)));
            rows.add(projected);
        }
        return obj("source_kind", "business_api", "items", rows, "total", raw.get("total"), "page", page, "page_size", size);
    }

    private JsonNode panel(String id) {
        ObjectNode c = customer(id).deepCopy(); String pid = text(c, "current_profile_id"); JsonNode profile = pid.isEmpty() ? JSON.nullNode() : read("/customer-profile/" + encode(pid));
        if (!pid.isEmpty()) require(pid.equals(text(profile, "profile_id")) && id.equals(text(profile, "customer_id"))
                && enterpriseId().equals(text(profile, "enterprise_id")) && profile.path("ended_at").asText("").isEmpty(), "当前画像与客户或企业不一致");
        JsonNode target = profile.path("target_snapshot"); String targetSource = "profile_snapshot";
        String tid = text(profile, "repurchase_target_id"); if (tid.isEmpty()) tid = text(target, "repurchase_target_id");
        String explicit = text(c, "current_repurchase_target_id");
        require(explicit.isEmpty() || tid.isEmpty() || explicit.equals(tid), "客户当前目标与画像不一致");
        if (tid.isEmpty()) tid = explicit;
        if (!target.isObject() && !tid.isEmpty()) { target = read("/repurchase-target/" + encode(tid)); targetSource = "business_api"; }
        if (!target.isObject()) target = JSON.nullNode();
        else {
            require(tid.equals(text(target, "repurchase_target_id")) && target.path("products").isArray() && !target.path("products").isEmpty(), "当前目标结构或身份无效");
            Set<String> products = new HashSet<>();
            for (JsonNode p : target.path("products")) require(!text(p, "product_id").isEmpty() && products.add(text(p, "product_id")) && !text(p, "name").isEmpty() && p.path("specification").isTextual(), "目标商品结构无效");
            require(products.contains(text(target, "core_product_id")) && products.contains(text(target, "cycle_product_id")), "目标核心商品或周期商品无效");
            target = target.deepCopy(); ((ObjectNode) target).put("source", targetSource);
        }
        c.set("current_repurchase_target_id", tid.isEmpty() ? JSON.nullNode() : JSON.valueToTree(tid));
        if (c.has("diseases")) require(c.path("diseases").isArray(), "客户疾病字段无效"); else c.set("diseases", JSON.createArrayNode());
        if(!c.has("business_diseases")) c.set("business_diseases", c.path("diseases"));
        if(!c.has("display_diseases")) c.set("display_diseases", c.path("diseases"));
        JsonNode orders = profile.get("orders"); String orderStatus = orders == null || orders.isNull() ? "unavailable" : orders.isArray() ? "business_api" : "invalid_response";
        if (!"business_api".equals(orderStatus)) orders = JSON.nullNode();
        ObjectNode usage = usage(target, orders);
        JsonNode dynamics = JSON.nullNode(); String dynamicsStatus = "no_current_profile";
        if (!pid.isEmpty() && target.isObject()) {
            dynamics = read("/customer/" + encode(id) + "/realtime-dynamics");
            require(dynamics.isObject(), "业务实时动态结构无效");
            if (!pid.equals(text(dynamics, "profile_id"))) { dynamics = JSON.nullNode(); dynamicsStatus = "profile_mismatch"; }
            else if (!sameTarget(target, dynamics.path("repurchase_target"))) { dynamics = JSON.nullNode(); dynamicsStatus = "target_products_mismatch"; }
            else if (!Set.of("READY", "STALE", "NOT_ANALYZED").contains(text(dynamics, "analysis_status"))) { dynamics = JSON.nullNode(); dynamicsStatus = "invalid_analysis_status"; }
            else {
                ObjectNode d = dynamics.deepCopy(); JsonNode sync = d.path("sync_context");
                if (text(d, "analysis_status").equals("READY") && (!pid.equals(text(sync, "profile_id")) || !sync.path("profile_version").equals(profile.path("version_no")))) {
                    dynamics = JSON.nullNode(); dynamicsStatus = "profile_version_mismatch";
                } else { d.set("analysis_revision", nullable(sync.get("analysis_revision"))); dynamics = d; dynamicsStatus = "business_api"; }
            }
        }
        ObjectNode context = null;
        if (target.isObject()) context = obj("customer_id", id, "profile_id", pid, "profile_version", profile.get("version_no"),
                "scoring_scope", "repurchase_target", "repurchase_target_id", tid, "products", target.get("products"),
                "core_product_id", target.get("core_product_id"), "cycle_product_id", target.get("cycle_product_id"), "target_source", targetSource,
                "target_snapshot_key", dynamics.get("target_snapshot_key"), "trusted_target", true, "commit_ready", false,
                "commit_blockers", List.of("当前为业务数据只读视图"));
        JsonNode customerBinding=customerAnalysisBinding(id,profile,dynamics,target);
        JsonNode concernBinding=customerBinding.isObject()?customerBinding:customerAnalysisBinding(id,profile,dynamics,target,true);
        if(dynamics.isObject()) {
            ((ObjectNode)dynamics).set("customer_analysis_binding",customerBinding.deepCopy());
            ((ObjectNode)dynamics).set("customer_concern_binding",concernBinding.deepCopy());
        }
        return obj("source_kind", "business_api", "sources", obj("customer", "business_api", "profile", pid.isEmpty() ? "unavailable" : "business_api",
                "target", target.isObject() ? "business_api" : "unavailable", "dynamics", dynamics.isObject() ? "business_api" : "unavailable", "product_usage", usage.path("customer_usage_max").path("used_days").isNumber() ? "business_api" : "unavailable"),
                "customer", c, "profile", profile, "target", target, "orders", orders, "orders_status", orderStatus,
                "dynamics", dynamics, "dynamics_status", dynamicsStatus, "product_usage", usage.get("products"),
                "customer_usage_max", usage.get("customer_usage_max"), "cycle_product_usage", usage.get("cycle_product_usage"), "analysis_context", context,
                "emotion_classification", savedEmotion(id,profile), "customer_analysis_binding",customerBinding,"customer_concern_binding",concernBinding);
    }
    private static boolean sameTarget(JsonNode target, JsonNode actual) {
        if (!actual.isObject() || !actual.path("products").isArray() || actual.path("products").size() != target.path("products").size()) return false;
        if (actual.hasNonNull("repurchase_target_id") && !actual.path("repurchase_target_id").equals(target.path("repurchase_target_id"))) return false;
        if (actual.hasNonNull("version_no") && target.hasNonNull("version_no") && !actual.path("version_no").equals(target.path("version_no"))) return false;
        Map<String, String> expected = new HashMap<>(), found = new HashMap<>();
        for (JsonNode p : target.path("products")) expected.put(text(p, "product_id"), text(p, "name") + "\u0000" + text(p, "specification"));
        for (JsonNode p : actual.path("products")) found.put(text(p, "product_id"), text(p, "name") + "\u0000" + text(p, "specification"));
        return found.size() == actual.path("products").size() && found.equals(expected);
    }
    private static Instant instant(JsonNode n) { try { return OffsetDateTime.parse(n.asText()).toInstant(); } catch (RuntimeException e) { return null; } }
    private static ObjectNode usage(JsonNode target, JsonNode orders) {
        Map<String, JsonNode> latest = new HashMap<>(); Set<String> unknown = new HashSet<>(); Instant now = Instant.now();
        for (JsonNode order : orders) {
            if (!order.path("products").isArray()) continue;
            if (Set.of("REFUNDED", "REFUNDED_INVALID").contains(text(order, "order_status").toUpperCase())) continue;
            Instant paid = instant(order.path("paid_at"));
            for (JsonNode product : order.path("products")) {
                String id = text(product, "product_id");
                if (paid == null) unknown.add(id);
                else if (!paid.isAfter(now) && (!latest.containsKey(id) || paid.isAfter(instant(latest.get(id).path("paid_at"))))) latest.put(id, order);
            }
        }
        ArrayNode products = JSON.createArrayNode(); ObjectNode max = obj("used_days", null, "product_id", null); JsonNode cycle = JSON.nullNode();
        for (JsonNode p : target.path("products")) {
            String id = text(p, "product_id"); JsonNode order = unknown.contains(id) ? null : latest.get(id);
            Instant received = order == null ? null : instant(order.path("received_at")); if (received != null && received.isAfter(now)) received = null;
            Long days = received == null ? null : ChronoUnit.DAYS.between(received.atZone(ZoneId.of("Asia/Shanghai")).toLocalDate(), now.atZone(ZoneId.of("Asia/Shanghai")).toLocalDate());
            ObjectNode row = p.deepCopy(); row.setAll(obj("last_order_id", order == null ? null : order.get("order_id"), "received_at", received == null ? null : order.get("received_at"), "used_days", days,
                    "status", unknown.contains(id) ? "order_recency_unknown" : days != null ? "derived_from_received_at" : order == null ? "no_order" : "latest_order_unreceived")); products.add(row);
            if (days != null && (max.path("used_days").isNull() || days > max.path("used_days").asLong())) max = obj("used_days", days, "product_id", id);
            if (id.equals(text(target, "cycle_product_id"))) cycle = obj("used_days", days, "product_id", id);
        }
        return obj("products", products, "customer_usage_max", max, "cycle_product_usage", cycle);
    }
    private JsonNode analysisStatus(String id) {
        JsonNode current = conversation(id), panel = panel(id), dynamics = panel.path("dynamics");
        JsonNode sync = dynamics.path("sync_context");
        require(!sync.isObject() || text(current, "conversation_id").equals(text(sync, "conversation_id")), "实时动态与当前会话不匹配");
        JsonNode binding=panel.path("customer_analysis_binding");
        Long through = text(binding,"status").equals("current")?binding.path("through_message_seq").asLong():null;
        String key = through!=null?text(binding,"through_message_key"):text(panel.path("profile"),"analyzed_through_message_key");
        if (through==null && !key.isEmpty()) {
            JsonNode page = messages(id, Map.of());
            for (JsonNode row : page.path("items")) if (key.equals(text(row,"message_key"))) through = row.path("seq").asLong();
        }
        return obj("source_kind", "business_api", "execution_owner", "upstream", "customer_id", id, "profile_id", current.get("customer_profile_id"), "conversation_id", current.get("conversation_id"),
                "analysis_revision", dynamics.get("analysis_revision"), "analyzed_through_seq", through,
                "through_message_key", key.isEmpty()?null:key, "pending", null, "reply", obj("status","idle","active",false), "emotion_classification", panel.path("emotion_classification"),
                "working_summary_context",obj("customer_id",id,"profile_id",current.get("customer_profile_id"),"conversation_id",current.get("conversation_id"),
                        "control_version",current.get("control_version"),"last_message_seq",current.get("last_message_seq"),
                        "target_id",panel.path("target").get("repurchase_target_id"),"target_hash",panel.path("target").isObject()?hash(RoundScoreAgent.canonical(panel.path("target"))):null,
                        "analysis_revision",dynamics.get("analysis_revision")),
                "analysis_status", dynamics.get("analysis_status"), "customer_analysis_binding",binding,
                "customer_concern_binding",panel.path("customer_concern_binding"),"disease_observations", JSON.createArrayNode());
    }

    private ObjectNode customerCreateOptions() {
        ArrayNode sources = JSON.createArrayNode().add(obj("value", "短信", "label", "短信"));
        return obj("targets", targets(), "sources", sources, "source_kind", "configuration");
    }

    private ArrayNode targets() {
        ArrayNode items = JSON.createArrayNode(); long total = -1;
        for (int page=1; page<=100; page++) {
            JsonNode result = upstream("GET", "/repurchase-target", Map.of("enabled","true","page",""+page,"page_size","100"),null);
            require(result.path("items").isArray() && result.path("total").isIntegralNumber(),"复购目标分页无效");
            if(total < 0) total=result.path("total").asLong(); else require(total==result.path("total").asLong(),"目标列表读取期间发生变化");
            result.path("items").forEach(items::add);
            if(items.size()>=total) { require(items.size()==total,"复购目标分页数量不一致"); return items; }
            require(!result.path("items").isEmpty(),"复购目标分页不完整");
        }
        throw new GatewayException(502,"复购目标超过分页上限");
    }
    private ObjectNode receiptStore() {
        try { if(Files.exists(receiptsPath)) return (ObjectNode)JSON.readTree(Files.readString(receiptsPath)); return obj(); }
        catch(IOException | ClassCastException e) { throw new GatewayException(503,"业务请求回执存储无法读取"); }
    }
    private void saveReceipts(ObjectNode store) {
        try {
            Files.createDirectories(receiptsPath.getParent()); Path temp=Files.createTempFile(receiptsPath.getParent(),"business-receipt-",".tmp");
            Files.writeString(temp,store.toString());
            Files.move(temp,receiptsPath,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
        } catch(IOException e) { throw new GatewayException(503,"无法保存业务原请求，请核对后重试"); }
    }
    private String receiptKey(String kind,String id) { return base+"|"+enterpriseId()+"|"+kind+"|"+id; }
    private synchronized JsonNode creationStatus(String id) {
        if(id.isEmpty() || id.length()>128) throw new GatewayException(400,"创建请求标识无效");
        JsonNode saved=receiptStore().path(receiptKey("create",id));
        return obj("status",saved.has("receipt")?((saved.path("target_binding_required").asBoolean()&&!text(saved,"target_binding_status").equals("saved"))||(saved.path("score_initialization_required").asBoolean()&&!text(saved,"score_initialization_status").equals("saved"))?"pending":"confirmed"):saved.isMissingNode()?"not_found":"unknown","request_id",id,"receipt",saved.get("receipt"));
    }
    private synchronized JsonNode createDemo(JsonNode body) {
        employee(); String requestId=required(body,"request_id",128), name=required(body,"username",128);
        if(name.contains("\n")||name.contains("\r")) throw new GatewayException(400,"客户名称须为单行");
        String scene=text(body,"scenario"); if(scene.isEmpty()) scene="new";
        Map<String,String> scenes=Map.of("new","FIRST_CONSULTATION","repurchase","HISTORICAL_REPURCHASE","outside_cycle","OUT_OF_CYCLE");
        if(!scenes.containsKey(scene)) throw new GatewayException(400,"客户初始场景无效");
        ObjectNode payload=obj("request_id",requestId,"wechat_name",name,"initial_scene",scenes.get(scene),"user_source",body.path("user_source").asText("其他"));
        for(String f:List.of("mobile","gender")) if(body.has(f)) payload.set(f,body.get(f));
        if(!scene.equals("new"))for(String f:List.of("target_product","repurchase_orders"))if(body.has(f))payload.set(f,body.get(f));
        if(!scene.equals("new")&&!payload.path("target_product").isObject()) throw new GatewayException(400,"复购场景须提供完整历史订单及目标商品");
        ObjectNode store=receiptStore(); String key=receiptKey("create",requestId); JsonNode old=store.get(key);
        if(old!=null) { if(!old.path("body").equals(body)) throw new GatewayException(409,"原创建请求标识对应其他内容"); if(old.has("receipt")) return finishCreatedTarget(key,(ObjectNode)old.deepCopy()); }
        boolean bindTarget=scene.equals("new")&&(body.has("scenario")||body.has("repurchase_target_id")||body.has("product_id"));
        if(old==null&&bindTarget)try {validateCreatedTarget(body);}
        catch(GatewayException invalid) {
            if(invalid.status==400||invalid.status==404||invalid.status==422)
                throw new GatewayException(400,invalid.getMessage(),requestId);
            throw invalid;
        }
        ObjectNode entry=old==null?obj("body",body,"payload",payload,"submitted_at",Instant.now().toString(),"score_initialization_required",true,"score_initialization_status","pending",
                "target_binding_required",bindTarget,"target_binding_status",bindTarget?"pending":"not_required"):(ObjectNode)old.deepCopy();
        store.set(key,entry); saveReceipts(store);
        JsonNode result=upstream("POST","/demo/customers",Map.of(),entry.path("payload"));
        require(!text(result,"customer_id").isEmpty()&&!text(result,"conversation_id").isEmpty()&&result.path("created").isBoolean(),"客户创建回执无效，请核对原请求");
        conversations.put(text(result,"customer_id"),text(result,"conversation_id"));
        ObjectNode receipt=result.deepCopy(); receipt.put("request_id",requestId).put("display_name",name).put("welcome_status","not_requested").put("user_source",text(payload,"user_source"));
        if(entry.path("score_initialization_required").asBoolean())receipt.put("score_initialization_required",true).put("score_initialization_status","pending");
        entry.set("receipt",receipt); store.set(key,entry); saveReceipts(store);
        entryScenarios.put(base+"|"+enterpriseId()+"|"+text(receipt,"customer_id")+"|"+text(receipt,"conversation_id"),scene);
        return finishCreatedTarget(key,entry);
    }
    private JsonNode validateCreatedTarget(JsonNode body) {
        String tid=required(body,"repurchase_target_id",128),product=required(body,"product_id",128);
        JsonNode target=read("/repurchase-target/"+encode(tid));
        require(tid.equals(text(target,"repurchase_target_id")),"目标商品对应的目标身份无效");
        boolean found=false;for(JsonNode row:target.path("products"))if(product.equals(text(row,"product_id")))found=true;
        if(!target.path("enabled").asBoolean()||!found)throw new GatewayException(400,"目标商品已变化或停用，请重新选择");
        return target;
    }
    /** Persist the upstream identity before binding, so recovery never creates a replacement customer. */
    private JsonNode finishCreatedTarget(String key,ObjectNode entry) {
        if(!entry.path("target_binding_required").asBoolean()||text(entry,"target_binding_status").equals("saved"))return entry.path("receipt").deepCopy();
        JsonNode body=entry.path("body"),target=validateCreatedTarget(body);
        String tid=text(body,"repurchase_target_id"),cid=text(entry.path("receipt"),"customer_id");
        JsonNode before=customer(cid);
        require(enterpriseId().equals(text(before,"enterprise_id")),"创建客户企业归属不一致，未绑定目标");
        String current=text(before,"current_repurchase_target_id");if(current.isEmpty())current=text(before,"repurchase_target_id");
        if(!tid.equals(current)||text(before,"current_profile_id").isEmpty())
            upstream("PATCH","/customer/"+encode(cid),Map.of(),obj("repurchase_target_id",tid));
        JsonNode confirmed=customer(cid);String actual=text(confirmed,"current_repurchase_target_id");
        if(actual.isEmpty())actual=text(confirmed,"repurchase_target_id");
        String pid=text(confirmed,"current_profile_id");
        require(enterpriseId().equals(text(confirmed,"enterprise_id"))&&tid.equals(actual)&&!pid.isEmpty(),"首次咨询目标绑定尚未回读确认，请使用原请求重试");
        JsonNode profile=read("/customer-profile/"+encode(pid)),active=conversation(cid);
        require(pid.equals(text(profile,"profile_id"))&&cid.equals(text(profile,"customer_id"))
                &&enterpriseId().equals(text(profile,"enterprise_id"))&&profile.path("ended_at").isNull()
                &&tid.equals(text(profile,"repurchase_target_id"))&&sameTarget(target,profile.path("target_snapshot"))
                &&pid.equals(text(active,"customer_profile_id"))
                &&text(entry.path("receipt"),"conversation_id").equals(text(active,"conversation_id")),
                "首次咨询目标画像或固定会话回读不一致，请使用原请求重试");
        ObjectNode receipt=(ObjectNode)entry.path("receipt");receipt.put("profile_id",pid).put("repurchase_target_id",tid)
                .put("product_id",text(body,"product_id")).put("target_binding_status","saved");
        entry.put("target_binding_status","saved");
        entry.set("target_binding_readback",obj("customer",confirmed,"profile",profile,"conversation",active));
        ObjectNode store=receiptStore();store.set(key,entry);saveReceipts(store);return receipt.deepCopy();
    }
    /** New creation only; durable payload recovery never recomputes the baseline. */
    synchronized JsonNode initializeCreatedScore(String createRequest) {
        String key=receiptKey("create",createRequest);
        ObjectNode store=receiptStore();JsonNode entry=store.path(key);
        if(!entry.path("score_initialization_required").asBoolean())return JSON.nullNode();
        require(entry.has("receipt"),"客户创建尚未获得回执");
        require(!entry.path("target_binding_required").asBoolean()||text(entry,"target_binding_status").equals("saved"),"目标绑定尚未回读确认，未初始化积分");
        String cid=text(entry.path("receipt"),"customer_id"),conv=text(entry.path("receipt"),"conversation_id");
        String initKey=receiptKey("creation-score",createRequest);
        JsonNode previous=store.path(initKey);ObjectNode record;
        if(text(previous,"persistence_status").equals("saved"))return previous.deepCopy();
        if(previous.has("payload"))record=previous.deepCopy();
        else {
            JsonNode before=read("/customer/"+encode(cid)+"/realtime-dynamics");
            JsonNode view=panel(cid),active=conversation(cid);
            JsonNode after=read("/customer/"+encode(cid)+"/realtime-dynamics"),context=after.path("sync_context");
            String pid=text(view.path("profile"),"profile_id");
            if(!before.path("sync_context").equals(context)||!pid.equals(text(context,"profile_id"))
                    ||!pid.equals(text(entry.path("receipt"),"profile_id"))||!conv.equals(text(context,"conversation_id"))
                    ||!conv.equals(text(active,"conversation_id"))||!pid.equals(text(active,"customer_profile_id"))
                    ||!FullSalesAnalysisPayload.sameValue(view.path("profile").path("version_no"),context.path("profile_version"))
                    ||active.path("last_message_seq").asLong()!=0||!context.path("through_message_key").isNull()
                    ||context.path("analysis_revision").asLong()!=0)
                throw new GatewayException(409,"创建初始化画像或消息版本已变化，未覆盖已有分析");
            JsonNode target=view.path("target");
            String owner="business-"+hash(Integer.toHexString(base.hashCode())+"|"+enterpriseId()+"|"+text(employee(),"user_id")+"|"+cid+"|"+conv);
            String request="score-init-"+hash(createRequest);
            ObjectNode binding=obj("scope",owner,"enterprise_id",enterpriseId(),"account_id",text(employee(),"user_id"),
                    "customer_id",cid,"profile_id",pid,"target_id",target.path("repurchase_target_id"),
                    "target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(target)),"conversation_id",conv);
            ObjectNode input=obj("binding",binding,"orders",view.path("orders"),"target",target,"now",Instant.now().toString(),"rule_version",RoundScoreContext.RULE_VERSION);
            ObjectNode result;
            try {result=RoundScoreCalculator.initializeScore(input);}
            catch(IOException error){throw new GatewayException(502,"初始化计分失败: "+error.getMessage());}
            result.set("binding",binding.deepCopy());
            ObjectNode payload=obj("schema_version",1,"request_id",request,"context",context,
                    "producer",obj("type","AGENT","run_id",request,"workflow_version","creation-score-initialization-v1"),
                    "stage_assessment",obj("initial_stage",result.path("initial_stage"),"current_stage",result.path("current_stage"),"reason","创建画像时依据已有订单初始化积分"));
            ObjectNode fields=payload.putObject("analysis");fields.set("current_round_score",result.path("current_round_score"));fields.putArray("customer_states");
            for(String field:List.of("concern","intent","ai_action_suggestion","recommended_script","emotion_score","purchase_intent_score","predicted_repurchase_rate","calibration_metadata"))fields.putNull(field);
            record=obj("create_request_id",createRequest,"request_id",request,"customer_id",cid,"conversation_id",conv,"profile_id",pid,
                    "snapshot",obj("profile",view.path("profile"),"orders",view.path("orders"),"target",target,"sync_context",context,"now",input.path("now")),
                    "input",input,"result",result,"payload",payload,"persistence_status","pending");
            store.set(initKey,record);saveReceipts(store);
        }
        if(!record.has("upstream_receipt")) {
            JsonNode receipt=upstream("POST","/customer/realtime-dynamics/"+encode(cid),Map.of(),record.path("payload"));
            record.set("upstream_receipt",receipt);store=receiptStore();store.set(initKey,record);saveReceipts(store);
        }
        JsonNode actual=read("/customer/"+encode(cid)+"/realtime-dynamics"),active=conversation(cid);
        JsonNode receipt=record.path("upstream_receipt"),payload=record.path("payload"),context=actual.path("sync_context");
        require(text(payload,"request_id").equals(text(receipt,"request_id"))&&text(record,"profile_id").equals(text(receipt,"profile_id"))
                &&text(record,"profile_id").equals(text(actual,"profile_id"))&&text(record,"profile_id").equals(text(active,"customer_profile_id"))
                &&conv.equals(text(active,"conversation_id"))&&conv.equals(text(context,"conversation_id"))
                &&text(actual,"analysis_status").equals("READY")&&context.path("through_message_key").isNull()&&active.path("last_message_seq").asLong()==0
                &&FullSalesAnalysisPayload.sameValue(receipt.path("profile_version"),context.path("profile_version"))
                &&FullSalesAnalysisPayload.sameValue(receipt.path("analysis_revision"),context.path("analysis_revision"))
                &&FullSalesAnalysisPayload.sameValue(active.path("control_version"),payload.path("context").path("control_version")),"初始化保存未获当前业务回读确认");
        for(String field:FullSalesAnalysisPayload.READBACK_FIELDS)
            require(FullSalesAnalysisPayload.sameValue(actual.path(field),payload.path("analysis").path(field)),"初始化回读不一致: "+field);
        for(String field:List.of("initial_stage","current_stage"))
            require(actual.path(field).equals(payload.path("stage_assessment").path(field)),"初始化等级回读不一致: "+field);
        record.set("readback",actual);record.put("persistence_status","saved");
        store=receiptStore();store.set(initKey,record);saveReceipts(store);return record.deepCopy();
    }

    synchronized JsonNode completeCreatedScore(String request) {
        ObjectNode store=receiptStore();String key=receiptKey("create",request);ObjectNode entry=(ObjectNode)store.path(key);
        JsonNode saved=store.path(receiptKey("creation-score",request));
        require(text(saved,"persistence_status").equals("saved"),"创建积分尚未保存");
        entry.put("score_initialization_status","saved");ObjectNode receipt=(ObjectNode)entry.path("receipt");
        receipt.put("score_initialization_status","saved");
        receipt.set("score_initialization",obj("request_id",saved.path("request_id"),"profile_id",saved.path("profile_id"),
                "initial_score",saved.path("result").path("initial_score"),"current_round_score",saved.path("result").path("current_round_score"),
                "initial_stage",saved.path("result").path("initial_stage"),"current_stage",saved.path("result").path("current_stage")));
        store.set(key,entry);saveReceipts(store);return receipt.deepCopy();
    }

    synchronized void ensureCreatedScoreReady(String cid) {
        String prefix=base+"|"+enterpriseId()+"|create|";
        var entries=receiptStore().fields();
        while(entries.hasNext()) {
            var row=entries.next();JsonNode value=row.getValue();
            if(row.getKey().startsWith(prefix)&&cid.equals(text(value.path("receipt"),"customer_id"))
                    &&value.path("score_initialization_required").asBoolean()&&!text(value,"score_initialization_status").equals("saved"))
                throw new GatewayException(409,"创建积分初始化未完成，请使用原创建请求恢复");
        }
    }

    private synchronized JsonNode demoDirectory() {
        employee(); ArrayNode items=JSON.createArrayNode(); Set<String> seen=new HashSet<>(); String prefix=base+"|"+enterpriseId()+"|create|";
        var fields=receiptStore().fields();
        while(fields.hasNext()) { var row=fields.next(); if(!row.getKey().startsWith(prefix)||!row.getValue().has("receipt"))continue;
            JsonNode r=row.getValue().path("receipt"); String id=text(r,"customer_id"); if(seen.add(id))items.add(obj("customer_id",id,"display_name",r.get("display_name"),"conversation_id",r.get("conversation_id"))); }
        return obj("customers",items,"total",items.size(),"source_kind","business_api");
    }
    private JsonNode sendMessage(String id, JsonNode body, boolean human) {
        return syncMessage(id, body, human ? 2 : 1, "sales-workbench", !human);
    }

    /** The two web pages use the business conversation as their shared inbox. */
    public JsonNode businessSend(String id, JsonNode body, int senderType) {
        if (senderType < 1 || senderType > 3) throw new GatewayException(400, "消息发送者类型无效");
        required(body, "conversation_id", 128);
        return syncMessage(id, body, senderType, "sales-agentscope-web", false);
    }

    private synchronized JsonNode syncMessage(String id, JsonNode body, int sender, String source, boolean demoOnly) {
        JsonNode e = employee(), c = customer(id);
        if (demoOnly && !c.path("is_demo").asBoolean(false)) throw new GatewayException(403, "仅测试客户允许模拟客户发言");
        JsonNode current = conversation(id);
        String clientId = required(body,"client_message_id",128), content = sender==3?generatedReplyText(body):required(body,"text",32768), cid = text(current,"conversation_id");
        if ((sender == 1 || body.has("conversation_id")) && !cid.equals(required(body,"conversation_id",128)))
            throw new GatewayException(409,"客户页与固定会话不一致");
        String role = sender == 1 ? "customer" : sender == 2 ? "human" : "ai";
        String namespace = source.equals("sales-workbench") ? (sender == 2 ? "human-message" : "demo-message") : "web-" + sender + "-" + text(e,"user_id");
        String key = receiptKey(namespace,id+"|"+clientId);
        ObjectNode store = receiptStore(); JsonNode old = store.get(key);
        if (old != null && !old.path("body").equals(body)) throw new GatewayException(409,"原消息标识对应其他内容或会话");
        if (old != null && old.has("receipt")) return old.get("receipt");
        boolean pendingVisible=false;
        if(sender!=1&&old!=null&&old.has("payload")&&!old.has("upstream_receipt")) {
            // A lost POST response must recover the same message key, even when its own message advanced the watermark.
            for(JsonNode row:businessHistory(id))if(text(row,"message_key").equals(text(old.path("payload"),"message_key"))
                    &&text(row,"content").equals(content)&&text(row,"role").equals(role)
                    &&nullable(row.get("customer_profile_id")).equals(nullable(old.path("payload").get("customer_profile_id")))
                    &&(sender!=2||text(row,"sender_user_id").equals(text(e,"user_id")))
                    &&row.path("seq").asLong()==current.path("last_message_seq").asLong())pendingVisible=true;
        }
        if (sender != 1 && (old == null || !old.has("upstream_receipt"))) {
            String expectedMode = sender == 2 ? "human" : "ai";
            if (!text(current,"reception_mode").equals(expectedMode))
                throw new GatewayException(409,sender == 2 ? "人工回复需要人工接待状态" : "自动回复需要 AI 接待状态");
            if (!body.path("expected_control_version").isIntegralNumber() || !body.path("expected_last_message_seq").isIntegralNumber()
                    || body.path("expected_control_version").asLong() != current.path("control_version").asLong()
                    || !pendingVisible&&body.path("expected_last_message_seq").asLong() != current.path("last_message_seq").asLong())
                throw new GatewayException(409,"会话控制版本或消息序号已变化，请刷新后重试");
        }
        String messageKey = (source.equals("sales-workbench") ? (sender == 2 ? "human-" : "customer-demo-") : "harness-web-" + sender + "-") + hash(clientId);
        ObjectNode payload = old != null ? (ObjectNode)old.path("payload").deepCopy() : obj(
                "enterprise_id",enterpriseId(),"customer_id",id,"source",source,"message_key",messageKey,"external_message_id",clientId,
                "ingest_type",1,"sender_type",sender,"sender_user_id",sender==2?text(e,"user_id"):null,
                "customer_profile_id",current.get("customer_profile_id"),"message_type",1,"content",obj("text",content),
                "sent_at",Instant.now().truncatedTo(ChronoUnit.MILLIS).toString());
        ObjectNode entry = old == null ? obj("body",body,"payload",payload,"conversation_id",cid) : (ObjectNode)old.deepCopy();
        if (!text(entry,"conversation_id").equals(cid)) throw new GatewayException(409,"原消息对应的会话已变化");
        store.set(key,entry); saveReceipts(store);
        JsonNode result = entry.has("upstream_receipt") ? entry.path("upstream_receipt") : upstream("POST","/conversation/message/sync",Map.of(),payload);
        require(cid.equals(text(result,"conversation_id")) && !text(result,"message_id").isEmpty()
                && result.path("seq").isIntegralNumber() && result.path("seq").asLong()>0 && result.path("created").isBoolean(),"业务消息回执身份无效，请核对原消息");
        require(nullable(result.get("customer_profile_id")).equals(nullable(payload.get("customer_profile_id"))),"业务消息回执画像不匹配");
        entry.set("upstream_receipt",result); store.set(key,entry); saveReceipts(store);
        long committedSeq=result.path("seq").asLong(), lastSeq=conversation(id).path("last_message_seq").asLong();
        Map<String,String> readbackQuery=committedSeq<lastSeq?Map.of("limit","1","before_seq",Long.toString(committedSeq+1)):Map.of("limit","1");
        JsonNode page = messages(id,readbackQuery); boolean found = false;
        for (JsonNode row : page.path("items")) if (row.path("message_id").equals(result.path("message_id"))
                && row.path("seq").asLong()==result.path("seq").asLong() && text(row,"content").equals(content) && text(row,"role").equals(role)
                && nullable(row.get("customer_profile_id")).equals(nullable(payload.get("customer_profile_id")))
                && (sender!=2 || text(row,"sender_user_id").equals(text(e,"user_id")))) found=true;
        if (!found) throw new GatewayException(409,"消息已提交但业务聊天回读未确认，请使用原消息标识核对");
        ObjectNode receipt = obj("status",sender==1?"received":"visible","message_id",result.get("message_id"),"conversation_id",cid,"seq",result.get("seq"),
                "already_visible",!result.path("created").asBoolean(),"already_received",!result.path("created").asBoolean(),"source_kind","business_api","delivery_channel","web");
        entry.set("receipt",receipt); store.set(key,entry); saveReceipts(store); return receipt;
    }

    /** Verified original sync receipt, not a derived or replacement message identity. */
    synchronized String businessMessageKey(String id, String request, String conversation, long seq, String content) {
        JsonNode record=receiptStore().path(receiptKey("web-1-"+text(employee(),"user_id"),id+"|"+request));
        require(conversation.equals(text(record,"conversation_id"))
                && record.path("receipt").path("seq").asLong()==seq
                && record.path("body").path("text").asText().equals(content)
                && !text(record.path("payload"),"message_key").isEmpty(),"购买意向原消息回执绑定无效");
        return text(record.path("payload"),"message_key");
    }

    /** Persist only current customer-provided basic fields through the existing customer PATCH. */
    public synchronized JsonNode saveBasicInfo(String id, String conversationId, String requestId, long throughSeq,
                                              String expectedProfileId, String content, JsonNode analysis) {
        JsonNode binding=analysis.path("binding");
        require(id.equals(text(binding,"customer_id")) && conversationId.equals(text(binding,"conversation_id"))
                && requestId.equals(text(binding,"request_id")) && throughSeq==binding.path("through_message_seq").asLong(-1)
                && expectedProfileId.equals(text(binding,"profile_id")) && enterpriseId().equals(text(binding,"enterprise_id"))
                && text(employee(),"user_id").equals(text(binding,"account_id")),"基础资料原请求绑定无效");
        JsonNode current=conversation(id), before=customer(id);
        if(!conversationId.equals(text(current,"conversation_id")) || !expectedProfileId.equals(text(current,"customer_profile_id"))
                || !current.path("control_version").equals(binding.path("business_control_version")))
            throw new GatewayException(409,"基础资料所属会话、画像或控制版本已变化");
        JsonNode source=null;
        for(JsonNode row:businessHistory(id)) if(text(row,"role").equals("customer")) {
            if(row.path("seq").asLong()>throughSeq)throw new GatewayException(409,"出现更新的客户消息，旧资料不得覆盖");
            if(row.path("seq").asLong()==throughSeq)source=row;
        }
        require(source!=null && content.equals(text(source,"content"))
                && text(binding,"through_message_key").equals(text(source,"message_key").isEmpty()?text(source,"message_id"):text(source,"message_key")),
                "基础资料来源消息或原文不匹配");
        String key=receiptKey("basic-info",id+"|"+conversationId+"|"+requestId);
        ObjectNode store=receiptStore();JsonNode previous=store.path(key);
        if(previous.isObject() && (!content.equals(text(previous,"source_text")) || !analysis.equals(previous.path("analysis"))))
            throw new GatewayException(409,"原资料请求对应其他内容");
        ObjectNode patch;
        try { patch=previous.path("patch") instanceof ObjectNode p?p.deepCopy():BasicInfoSavePayload.build(before,analysis,content); }
        catch(IOException invalid) {throw new GatewayException(422,"基础资料映射失败："+invalid.getMessage());}
        if(previous.isObject() && text(previous,"persistence_status").equals("saved")) {
            if(!basicInfoMatches(before,patch))throw new GatewayException(409,"原资料已保存，当前值已变化，未重复覆盖");
            return previous.deepCopy();
        }
        ObjectNode record=previous instanceof ObjectNode old?old.deepCopy():obj("schema_version",1,"source","customer_message",
                "enterprise_id",enterpriseId(),"account_id",text(employee(),"user_id"),"customer_id",id,"profile_id",expectedProfileId,
                "conversation_id",conversationId,"request_id",requestId,"through_message_key",binding.path("through_message_key"),
                "through_message_seq",throughSeq,"source_text",content,"analysis",analysis,"patch",patch,"before",basicInfoFields(before,patch));
        record.put("persistence_status",patch.isEmpty()?"no_changes":"pending");store.set(key,record);saveReceipts(store);
        if(patch.isEmpty())return record.deepCopy();
        try {
            // An uncertain prior request is recovered by readback before considering another PATCH.
            if(!basicInfoMatches(before,patch)) {
                if(previous.isObject() && !basicInfoFields(before,patch).equals(record.path("before")))
                    throw new GatewayException(409,"资料在原请求后已变化，未重复覆盖");
                upstream("PATCH","/customer/"+encode(id),Map.of(),patch);
            }
            JsonNode saved=customer(id), after=conversation(id);
            require(basicInfoMatches(saved,patch),"基础资料写入未获独立回读确认");
            if(!conversationId.equals(text(after,"conversation_id")) || !expectedProfileId.equals(text(after,"customer_profile_id"))
                    || !after.path("control_version").equals(current.path("control_version"))
                    || !after.path("last_message_seq").equals(current.path("last_message_seq")))
                throw new GatewayException(409,"基础资料回读时会话或消息版本已变化");
            record.set("readback",basicInfoFields(saved,patch));record.put("persistence_status","saved").put("saved_at",Instant.now().toString());
            record.remove("error");store.set(key,record);saveReceipts(store);return record.deepCopy();
        } catch(GatewayException failure) {
            record.put("persistence_status",failure.status==409?"conflict":"failed").put("error",failure.getMessage());
            store.set(key,record);saveReceipts(store);throw failure;
        }
    }
    private static ObjectNode basicInfoFields(JsonNode customer,JsonNode patch) {
        ObjectNode result=JSON.createObjectNode();
        patch.fieldNames().forEachRemaining(field->result.set(field,nullable(field.equals("diseases") && customer.path("manual_diseases").isArray()
                ?customer.get("manual_diseases"):customer.get(field))));
        return result;
    }
    private static boolean basicInfoMatches(JsonNode customer,JsonNode patch) {
        return basicInfoFields(customer,patch).equals(patch);
    }

    /** CAS update only emotion_summary, then independently read the business profile. */
    public synchronized JsonNode saveEmotionSummary(String id, String conversationId, String requestId, long throughSeq, String expectedProfileId, JsonNode summary) {
        JsonNode current = conversation(id);
        if (!conversationId.equals(text(current, "conversation_id"))) throw new GatewayException(409,"情绪结果所属会话已变化");
        String pid = text(current, "customer_profile_id");
        if (pid.isEmpty()) throw new GatewayException(409,"客户尚无当前画像，情绪未写入业务库");
        if(!pid.equals(expectedProfileId)) throw new GatewayException(409,"情绪分析期间当前画像已变化");
        JsonNode profile = read("/customer-profile/" + encode(pid));
        require(pid.equals(text(profile,"profile_id")) && id.equals(text(profile,"customer_id"))
                && enterpriseId().equals(text(profile,"enterprise_id")) && profile.path("ended_at").asText("").isEmpty()
                && profile.path("version_no").isIntegralNumber(),"情绪写入画像身份或版本无效");
        JsonNode target = null;
        for (JsonNode row : businessHistory(id)) if (text(row,"role").equals("customer")) {
            if (row.path("seq").asLong() > throughSeq) throw new GatewayException(409,"出现更新的客户消息，旧情绪结果不得覆盖");
            if (row.path("seq").asLong() == throughSeq) target = row;
        }
        require(target != null,"情绪来源消息不存在");
        require(summary.isObject() && summary.size()==2 && summary.has("text") && summary.has("evidence")
                && (summary.path("evidence").isNull() || summary.path("evidence").isTextual()
                    && text(target,"content").contains(summary.path("evidence").asText())),"情绪摘要格式或原文证据无效");
        String messageKey = text(target,"message_key"); if(messageKey.isEmpty()) messageKey=text(target,"message_id");
        String key = receiptKey("emotion-summary",id+"|"+pid);
        ObjectNode store = receiptStore(); JsonNode previous=store.path(key);
        if (requestId.equals(text(previous,"request_id")) && previous.path("summary").equals(profile.path("emotion_summary"))
                && text(previous,"persistence_status").equals("saved")) return previous.deepCopy();
        boolean original=requestId.equals(text(previous,"request_id"));
        if(original&&(!conversationId.equals(text(previous,"conversation_id"))||previous.path("through_message_seq").asLong()!=throughSeq
                ||!messageKey.equals(text(previous,"through_message_key"))
                ||!previous.path("summary").path("text").equals(summary.path("text"))
                ||!previous.path("summary").path("evidence").equals(summary.path("evidence"))))
            throw new GatewayException(409,"原情绪请求不能更换内容、消息或会话");
        ObjectNode record = original?(ObjectNode)previous.deepCopy():obj("schema_version",1,"source","harness_business_api","enterprise_id",enterpriseId(),
                "customer_id",id,"profile_id",pid,"conversation_id",conversationId,"request_id",requestId,
                "through_message_key",messageKey,"through_message_seq",throughSeq,"task_status","completed",
                "persistence_status","pending","expected_version",profile.path("version_no"),"summary",summary);
        long expectedVersion=record.path("expected_version").asLong();
        boolean recovered=original&&profile.path("version_no").asLong()==expectedVersion+1
                &&profile.path("emotion_summary").path("text").equals(summary.path("text"))
                &&profile.path("emotion_summary").path("evidence").equals(summary.path("evidence"));
        if(original&&!recovered&&profile.path("version_no").asLong()!=expectedVersion)
            throw new GatewayException(409,"原情绪请求后的画像版本已变化，未重复覆盖");
        store.set(key,record); saveReceipts(store);
        if(!recovered)upstream("PATCH","/customer-profile/"+encode(pid),Map.of(),obj("expected_version",record.path("expected_version"),"emotion_summary",summary));
        JsonNode saved=read("/customer-profile/"+encode(pid)), after=conversation(id);
        require(pid.equals(text(saved,"profile_id")) && id.equals(text(saved,"customer_id"))
                && enterpriseId().equals(text(saved,"enterprise_id"))
                && saved.path("emotion_summary").path("text").equals(summary.path("text"))
                && saved.path("emotion_summary").path("evidence").equals(summary.path("evidence"))
                && saved.path("version_no").asLong()>expectedVersion,"情绪写入未获业务回读确认");
        if(!pid.equals(text(after,"customer_profile_id")) || !conversationId.equals(text(after,"conversation_id")))
            throw new GatewayException(409,"情绪回读时当前画像或会话已变化");
        record.set("summary",saved.path("emotion_summary"));record.set("profile_version",saved.path("version_no"));
        record.put("persistence_status","saved");store.set(key,record);saveReceipts(store);return record.deepCopy();
    }

    /** Capture the server-issued CAS context after emotion persistence, before dialogue analysis. */
    synchronized JsonNode salesAnalysisSnapshot(String id,String conversationId,String requestId,long seq,String profileId,String content) {
        JsonNode current=conversation(id);
        if(!conversationId.equals(text(current,"conversation_id")) || !profileId.equals(text(current,"customer_profile_id")))
            throw new GatewayException(409,"销售分析所属会话或画像已变化");
        String messageKey=businessMessageKey(id,requestId,conversationId,seq,content);
        JsonNode snapshot=read("/customer/"+encode(id)+"/realtime-dynamics");
        JsonNode ctx=snapshot.path("sync_context");
        if(!ctx.isObject() || !profileId.equals(text(ctx,"profile_id")) || !conversationId.equals(text(ctx,"conversation_id"))
                || !messageKey.equals(text(ctx,"through_message_key")) || ctx.path("control_version").asLong()!=current.path("control_version").asLong())
            throw new GatewayException(409,"销售分析快照与原消息或接待版本不一致");
        return snapshot.deepCopy();
    }

    /** Read-only scoring snapshot after all auxiliary profile/analysis writes; never changes versions. */
    synchronized ObjectNode roundScoreSnapshot(String id,String conversationId,String requestId,long seq,String profileId,String content) {
        JsonNode before=salesAnalysisSnapshot(id,conversationId,requestId,seq,profileId,content);
        JsonNode view=panel(id);
        JsonNode after=salesAnalysisSnapshot(id,conversationId,requestId,seq,profileId,content);
        require(before.path("sync_context").equals(after.path("sync_context"))
                && view.path("profile").path("version_no").equals(after.path("sync_context").path("profile_version"))
                && profileId.equals(text(view.path("profile"),"profile_id")),"计分快照读取期间画像或分析版本变化");
        return obj("profile",view.path("profile"),"target",view.path("target"),
                "orders",view.path("orders"),"sync_context",after.path("sync_context"));
    }

    /** Preserve all other saved values, submit through server CAS, and confirm through independent GET. */
    synchronized JsonNode saveDialogueAnalysis(String id,String conversationId,String requestId,long seq,String content,JsonNode snapshot,JsonNode result) {
        String pid=text(snapshot.path("sync_context"),"profile_id");
        ObjectNode store=receiptStore();String key=receiptKey("dialogue-analysis",id+"|"+requestId);
        JsonNode previous=store.path(key);
        if(text(previous,"persistence_status").equals("saved")) {
            JsonNode savedFields;
            try {savedFields=ConcernSavePayload.fields(result);}catch(java.io.IOException invalid){throw new GatewayException(400,invalid.getMessage());}
            for(String field:new String[]{"concern","intent","ai_action_suggestion"})require(savedFields.path(field).equals(previous.path("payload").path("analysis").path(field)),"原销售分析请求的内容已变化");
            require(previous.path("payload").path("context").equals(snapshot.path("sync_context")),"原销售分析快照已变化");
            JsonNode actual=read("/customer/"+encode(id)+"/realtime-dynamics"),active=conversation(id);
            require(pid.equals(text(active,"customer_profile_id"))&&conversationId.equals(text(active,"conversation_id"))
                    && actual.path("sync_context").path("analysis_revision").equals(previous.path("upstream_receipt").path("analysis_revision")),"原销售分析已被新结果替换");
            for(String field:new String[]{"concern","intent","ai_action_suggestion"})require(actual.path(field).equals(savedFields.path(field)),"原销售分析回读已变化");
            return previous.deepCopy();
        }
        JsonNode current=salesAnalysisSnapshot(id,conversationId,requestId,seq,pid,content);
        if(!current.equals(snapshot))throw new GatewayException(409,"销售分析期间保存快照已变化，未覆盖");
        JsonNode binding=result.path("binding");
        require(id.equals(text(binding,"customer_id")) && pid.equals(text(binding,"profile_id"))
                && conversationId.equals(text(binding,"conversation_id")) && requestId.equals(text(binding,"request_id"))
                && binding.path("seq").asLong()==seq && text(binding,"message_key").equals(text(snapshot.path("sync_context"),"through_message_key"))
                && binding.path("profile_version").equals(snapshot.path("sync_context").path("profile_version")),"销售分析结果绑定无效");
        JsonNode calibration=snapshot.get("calibration_metadata");
        if(calibration==null && !snapshot.path("predicted_repurchase_rate").isNull()) {
            for(JsonNode saved:store)if(text(saved,"customer_id").equals(id)
                    && saved.path("upstream_receipt").path("analysis_revision").equals(snapshot.path("sync_context").path("analysis_revision")))
                calibration=saved.path("payload").path("analysis").get("calibration_metadata");
        }
        ObjectNode payload;
        try {payload=ConcernSavePayload.build(snapshot,result,requestId,calibration);}
        catch(java.io.IOException failure){throw new GatewayException(409,failure.getMessage());}
        if(previous.has("payload")&&!previous.path("payload").equals(payload))throw new GatewayException(409,"同一销售分析请求不能更换提交内容");
        ObjectNode record=obj("customer_id",id,"request_id",requestId,"conversation_id",conversationId,"profile_id",pid,
                "through_message_key",binding.path("message_key"),"through_message_seq",seq,"payload",payload,"persistence_status","pending");
        store.set(key,record);saveReceipts(store);
        JsonNode receipt=upstream("POST","/customer/realtime-dynamics/"+encode(id),Map.of(),payload);
        record.set("upstream_receipt",receipt);store.set(key,record);saveReceipts(store);
        JsonNode readback=read("/customer/"+encode(id)+"/realtime-dynamics");
        JsonNode after=conversation(id);
        require(requestId.equals(text(receipt,"request_id")) && pid.equals(text(receipt,"profile_id"))
                && pid.equals(text(readback,"profile_id")) && text(readback,"analysis_status").equals("READY")
                && receipt.path("analysis_revision").equals(readback.path("sync_context").path("analysis_revision"))
                && receipt.path("profile_version").equals(readback.path("sync_context").path("profile_version"))
                && pid.equals(text(after,"customer_profile_id")) && conversationId.equals(text(after,"conversation_id")),"销售分析保存未获当前业务回读确认");
        for(String field:new String[]{"concern","intent","ai_action_suggestion","current_round_score","customer_states","recommended_script","emotion_score","purchase_intent_score","predicted_repurchase_rate"})
            require(readback.path(field).equals(payload.path("analysis").path(field)),"销售分析回读字段不一致: "+field);
        for(String field:new String[]{"initial_stage","current_stage"})require(readback.path(field).equals(snapshot.path(field)),"销售分析保存改变了原阶段");
        if(!text(readback.path("sync_context"),"through_message_key").equals(text(binding,"message_key")))throw new GatewayException(409,"销售分析回读已出现更新消息");
        record.set("readback",readback);record.put("persistence_status","saved");store.set(key,record);saveReceipts(store);return record.deepCopy();
    }

    /** Submit one complete current-round analysis, with durable idempotency and independent readback. */
    synchronized JsonNode saveFullSalesAnalysis(String id,String conversationId,String requestId,long seq,String content,
                                                JsonNode snapshot,JsonNode purchase,JsonNode concern,JsonNode roundScore,String reply) {
        String pid=text(snapshot.path("sync_context"),"profile_id");
        ObjectNode payload;
        try {payload=FullSalesAnalysisPayload.build(snapshot,purchase,concern,roundScore,reply,requestId);}
        catch(java.io.IOException invalid){throw new GatewayException(400,invalid.getMessage());}
        JsonNode binding=concern.path("binding");
        require(id.equals(text(binding,"customer_id")) && pid.equals(text(binding,"profile_id"))
                && conversationId.equals(text(binding,"conversation_id")) && requestId.equals(text(binding,"request_id"))
                && binding.path("seq").asLong()==seq
                && text(binding,"message_key").equals(text(snapshot.path("sync_context"),"through_message_key"))
                && FullSalesAnalysisPayload.sameValue(binding.path("profile_version"),snapshot.path("sync_context").path("profile_version")),"本轮销售分析结果绑定无效");
        // Concern execution bindings come from the host, never from model-generated JSON.
        if(concern.has("execution_binding")) {
            JsonNode executed=concern.path("execution_binding"),scoreBinding=roundScore.path("binding");
            for(String field:new String[]{"customer_id","profile_id","conversation_id","request_id","profile_version","through_message_key","through_message_seq","control_version","business_control_version","analysis_revision","target_id","target_hash"})
                require(!executed.path(field).isMissingNode() && FullSalesAnalysisPayload.sameValue(executed.path(field),scoreBinding.path(field)),
                        "顾虑分析执行绑定不一致: "+field);
            if(executed.has("scope_key"))require(executed.path("scope_key").equals(scoreBinding.path("scope")),"顾虑分析作用域不一致");
            for(String field:new String[]{"enterprise_id","account_id"})if(executed.has(field))
                require(FullSalesAnalysisPayload.sameValue(executed.path(field),scoreBinding.path(field)),"顾虑分析账户绑定不一致: "+field);
        }
        for(JsonNode source:new JsonNode[]{purchase,roundScore}) {
            JsonNode bound=source.path("binding");
            String message=text(bound,"through_message_key");
            if(message.isBlank())message=text(bound,"message_key");
            JsonNode control=bound.hasNonNull("business_control_version")?bound.path("business_control_version"):bound.path("control_version");
            require(id.equals(text(bound,"customer_id")) && pid.equals(text(bound,"profile_id"))
                    && conversationId.equals(text(bound,"conversation_id")) && requestId.equals(text(bound,"request_id"))
                    && bound.path("through_message_seq").asLong(bound.path("seq").asLong())==seq
                    && message.equals(text(snapshot.path("sync_context"),"through_message_key"))
                    && FullSalesAnalysisPayload.sameValue(bound.path("profile_version"),snapshot.path("sync_context").path("profile_version"))
                    && FullSalesAnalysisPayload.sameValue(control,snapshot.path("sync_context").path("control_version")),
                    "本轮购买意向或计分结果绑定无效");
        }
        require(requestId.equals(text(roundScore,"original_request_id"))
                && FullSalesAnalysisPayload.sameValue(roundScore.path("binding").path("analysis_revision"),snapshot.path("sync_context").path("analysis_revision")),
                "本轮计分请求或分析版本无效");
        ObjectNode store=receiptStore();String key=receiptKey("full-sales-analysis",id+"|"+requestId);
        JsonNode previous=store.path(key);
        if(previous.has("payload")&&!FullSalesAnalysisPayload.sameValue(previous.path("payload"),payload))
            throw new GatewayException(409,"同一本轮销售分析请求不能更换提交内容");
        ObjectNode record=previous.has("payload")?previous.deepCopy():obj("customer_id",id,"request_id",requestId,"conversation_id",conversationId,"profile_id",pid,
                    "through_message_key",binding.path("message_key"),"through_message_seq",seq,
                    "payload",payload,"target_id",roundScore.path("binding").path("target_id"),
                    "target_hash",roundScore.path("binding").path("target_hash"),"persistence_status","pending");
        boolean attempted=previous.has("payload");String stage="snapshot";
        try {
            JsonNode receipt;
            if(previous.has("upstream_receipt"))receipt=record.path("upstream_receipt");
            else {
                // A durable pending payload may have reached upstream before a lost response/crash.
                // Repeat exactly that request to recover its upstream idempotent receipt.
                if(!previous.has("payload")) {
                    JsonNode current=salesAnalysisSnapshot(id,conversationId,requestId,seq,pid,content);
                    if(!current.path("sync_context").equals(snapshot.path("sync_context")))
                        throw new GatewayException(409,"本轮销售分析期间快照已变化，未覆盖");
                }
                record.put("persistence_status","pending");
                store.set(key,record);saveReceipts(store);attempted=true;
                stage="upstream_submit";
                receipt=upstream("POST","/customer/realtime-dynamics/"+encode(id),Map.of(),payload);
                record.set("upstream_receipt",receipt);store.set(key,record);saveReceipts(store);
            }
            stage="readback";
            JsonNode readback=read("/customer/"+encode(id)+"/realtime-dynamics"),after=conversation(id);
            record.set("readback",readback);
            require(requestId.equals(text(receipt,"request_id")) && pid.equals(text(receipt,"profile_id"))
                && pid.equals(text(readback,"profile_id")) && text(readback,"analysis_status").equals("READY")
                && receipt.path("analysis_revision").equals(readback.path("sync_context").path("analysis_revision"))
                && receipt.path("profile_version").equals(readback.path("sync_context").path("profile_version"))
                && pid.equals(text(after,"customer_profile_id")) && conversationId.equals(text(after,"conversation_id"))
                && FullSalesAnalysisPayload.sameValue(after.path("control_version"),payload.path("context").path("control_version"))
                && after.path("last_message_seq").asLong()==seq,
                "本轮销售分析保存未获当前业务回读确认");
            for(String field:FullSalesAnalysisPayload.READBACK_FIELDS)
                require(FullSalesAnalysisPayload.sameValue(payload.path("analysis").path(field),readback.path(field)),"本轮销售分析回读字段不一致: "+field);
            for(String field:new String[]{"initial_stage","current_stage"})
                require(readback.path(field).equals(payload.path("stage_assessment").path(field)),"本轮阶段回读不一致: "+field);
            if(!text(readback.path("sync_context"),"through_message_key").equals(text(binding,"message_key")))
                throw new GatewayException(409,"本轮销售分析回读已出现更新消息");
            record.put("persistence_status","saved");record.remove(java.util.List.of("error","error_stage","error_status"));
            store.set(key,record);saveReceipts(store);return record.deepCopy();
        }catch(GatewayException failure) {
            if(attempted) {
                record.put("persistence_status","failed").put("error",failure.getMessage())
                        .put("error_stage",stage).put("error_status",failure.status);
                store.set(key,record);saveReceipts(store);
            }
            throw failure;
        }
    }

    private synchronized JsonNode savedEmotion(String id, JsonNode profile) {
        if (!profile.isObject()) return JSON.nullNode();
        JsonNode record=receiptStore().path(receiptKey("emotion-summary",id+"|"+text(profile,"profile_id")));
        if(!text(record,"persistence_status").equals("saved") || !id.equals(text(record,"customer_id"))
                || !text(profile,"profile_id").equals(text(record,"profile_id"))
                || !record.path("summary").equals(profile.path("emotion_summary"))) return JSON.nullNode();
        ObjectNode result=record.deepCopy(); result.set("summary",profile.path("emotion_summary"));return result;
    }

    public JsonNode businessConversation(String id) { return conversation(id); }
    public JsonNode businessMessages(String id, Map<String,String> query) { return messages(id,query); }
    public JsonNode businessPanel(String id) { return panel(id); }
    public JsonNode businessReception(String id, JsonNode body) { return changeReception(id,body); }

    /** A rule event is permanent: retries recover its original receipt, never a new transition. */
    public synchronized JsonNode businessRuleHumanReception(String id, JsonNode body) {
        String event = required(body,"event_key",128), rule = required(body,"rule_code",128), reason = required(body,"reason",512);
        if (!body.path("expected_control_version").isIntegralNumber()
                || body.path("expected_control_version").asLong()<1 || body.path("expected_control_version").asLong()>9007199254740991L)
            throw new GatewayException(400,"接待控制版本无效");
        if (batchReads.get()!=null) batchReads.get().clear();
        JsonNode current = conversation(id); String cid = text(current,"conversation_id"), enterprise = enterpriseId();
        if (body.has("enterprise_id") && !enterprise.equals(required(body,"enterprise_id",128)))
            throw new GatewayException(403,"转人工企业与当前身份不一致");
        if (body.has("conversation_id") && !cid.equals(required(body,"conversation_id",128)))
            throw new GatewayException(409,"转人工事件与固定会话不一致");
        ObjectNode payload = obj("enterprise_id",enterprise,"event_key",event,"rule_code",rule,"reason",reason,
                "expected_control_version",body.path("expected_control_version"));
        String key = receiptKey("rule-human-reception",id+"|"+event);
        ObjectNode store = receiptStore(); JsonNode previous = store.path(key);
        if (previous.has("payload") && (!FullSalesAnalysisPayload.sameValue(previous.path("payload"),payload) || !cid.equals(text(previous,"conversation_id"))))
            throw new GatewayException(409,"原转人工事件不能更换内容、控制版本或会话");
        if (!previous.has("payload") && !FullSalesAnalysisPayload.sameValue(current.path("control_version"),payload.path("expected_control_version")))
            throw new GatewayException(409,"接待控制版本已变化，未执行旧转人工事件");
        ObjectNode record = previous.has("payload") ? previous.deepCopy()
                : obj("customer_id",id,"conversation_id",cid,"payload",payload);
        store.set(key,record); saveReceipts(store);
        JsonNode receipt;
        if (record.has("upstream_receipt")) receipt = record.path("upstream_receipt");
        else {
            // A pending event may already have committed. The upstream permanent key
            // replays that response even if a salesperson has since restored AUTO.
            receipt = upstream("POST","/conversation/human-reception/"+encode(cid),Map.of(),payload);
            record.set("upstream_receipt",receipt);store.set(key,record);saveReceipts(store);
        }
        long expected = payload.path("expected_control_version").asLong();
        require(text(receipt,"reception_mode").equals("HUMAN") && receipt.path("control_version").isIntegralNumber()
                && receipt.path("changed").isBoolean()
                && receipt.path("control_version").asLong()==expected+(receipt.path("changed").asBoolean()?1:0),
                "规则转人工回执无效");
        if (batchReads.get()!=null) batchReads.get().clear();
        JsonNode after = conversation(id);
        require(cid.equals(text(after,"conversation_id")) && id.equals(text(after,"customer_id"))
                && nullable(current.get("customer_profile_id")).equals(nullable(after.get("customer_profile_id")))
                && after.path("control_version").asLong()>=receipt.path("control_version").asLong(),
                "规则转人工回读身份或控制版本无效");
        boolean stale = after.path("control_version").asLong()>receipt.path("control_version").asLong();
        require(stale || text(after,"reception_mode").equals("human"),"规则转人工未获业务回读确认");
        record.set("readback",after);record.put("stale_event",stale);store.set(key,record);saveReceipts(store);
        ObjectNode result = receipt.deepCopy();result.set("readback",after);result.put("stale_event",stale);return result;
    }
    public JsonNode businessHistory(String id) {
        ArrayNode history = JSON.createArrayNode(); Set<String> ids = new HashSet<>();
        Map<String,String> cursor = Map.of("limit","100"); String conversationId = null;
        long bound = Long.MAX_VALUE;
        for (int page=0; page<100; page++) {
            JsonNode snapshot = messages(id,cursor);
            if (conversationId == null) { conversationId=text(snapshot,"conversation_id"); bound=snapshot.path("last_message_seq").asLong(); }
            require(conversationId.equals(text(snapshot,"conversation_id")),"历史读取期间会话身份变化");
            for (JsonNode row : snapshot.path("items")) if (row.path("seq").asLong()<=bound && ids.add(text(row,"message_id"))) history.add(row);
            if (!snapshot.path("has_more").asBoolean()) {
                List<JsonNode> sorted = new ArrayList<>(); history.forEach(sorted::add);
                sorted.sort(java.util.Comparator.comparingLong(row -> row.path("seq").asLong()));
                return JSON.valueToTree(sorted);
            }
            long next = snapshot.path("next_before_seq").asLong();
            if (cursor.containsKey("before_seq")) require(next<Long.parseLong(cursor.get("before_seq")),"历史分页未能前进");
            cursor=Map.of("limit","100","before_seq",Long.toString(next));
        }
        throw new GatewayException(502,"会话历史超过读取上限，未用不完整历史启动回复");
    }

    private synchronized JsonNode changeReception(String id,JsonNode body) {
        JsonNode current=conversation(id); String mode=required(body,"reception_mode",20);
        if(!Set.of("AUTO","HUMAN").contains(mode))throw new GatewayException(400,"接待模式无效");
        if(!body.path("expected_control_version").isIntegralNumber()||body.path("expected_control_version").asLong()<1)throw new GatewayException(400,"接待控制版本无效");
        JsonNode result=upstream("PATCH","/conversation/reception/"+encode(text(current,"conversation_id")),Map.of(),obj("reception_mode",mode,"expected_control_version",body.get("expected_control_version"),"reason",required(body,"reason",512)));
        require(mode.equals(text(result,"reception_mode"))&&result.path("control_version").isIntegralNumber()
                &&result.path("control_version").asLong()>=body.path("expected_control_version").asLong()
                &&result.path("changed").isBoolean(),"接待模式变更回执无效");return result;
    }
    private static String hash(String value) {
        try { return java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); }
        catch(java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    private synchronized JsonNode changeTarget(String id,JsonNode body) {
        customer(id); String target=required(body,"repurchase_target_id",128); read("/repurchase-target/"+encode(target));
        upstream("PATCH","/customer/"+encode(id),Map.of(),obj("repurchase_target_id",target));
        JsonNode confirmed=panel(id);require(target.equals(text(confirmed.path("target"),"repurchase_target_id")),"业务目标修改后的回读未确认原目标");return confirmed;
    }
    private synchronized JsonNode addDisease(String id,JsonNode body) {
        JsonNode c=customer(id);String name=required(body,"name",128);ArrayNode diseases=JSON.createArrayNode();boolean found=false;
        JsonNode manual=c.has("manual_diseases")?c.path("manual_diseases"):c.path("diseases");
        for(JsonNode d:manual){diseases.add(d);if(d.asText().equals(name))found=true;} if(!found)diseases.add(name);
        upstream("PATCH","/customer/"+encode(id),Map.of(),obj("diseases",diseases));
        JsonNode refreshed=customer(id);require(refreshed.path("diseases").isArray(),"疾病保存后回读无效");
        boolean exists=false; for(JsonNode d:refreshed.path("diseases"))if(d.asText().equals(name))exists=true;
        require(exists,"疾病保存回读未确认原名称");
        return obj("disease",obj("name",name),"display_diseases",refreshed.has("display_diseases")?refreshed.get("display_diseases"):refreshed.get("diseases"),
                "business_diseases",refreshed.has("business_diseases")?refreshed.get("business_diseases"):refreshed.get("diseases"),"target_diseases",refreshed.get("target_diseases"),"manual_diseases",refreshed.get("manual_diseases"));
    }
}
