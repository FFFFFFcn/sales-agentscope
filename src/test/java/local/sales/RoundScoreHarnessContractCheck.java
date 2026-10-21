package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated HTTP upstream plus injected semantic runner. Never reads production auth or calls a model. */
public final class RoundScoreHarnessContractCheck {
    static final ObjectMapper JSON = new ObjectMapper();
    static ObjectNode obj(Object... pairs) {
        ObjectNode n = JSON.createObjectNode();
        for (int i = 0; i < pairs.length; i += 2) n.set((String) pairs[i], JSON.valueToTree(pairs[i + 1]));
        return n;
    }
    static void check(boolean ok, String label) { if (!ok) throw new AssertionError(label); }
    static JsonNode call(HarnessServer app, String method, String op, JsonNode body) throws Exception {
        return app.dispatch(method, "/api/business/customers/1/" + op, Map.of(), body == null ? obj() : body);
    }
    static JsonNode customer(Path store) throws Exception {
        return HarnessStateStore.read(store).path("business_customers").elements().next();
    }
    static JsonNode done(Path store, String id) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
        JsonNode last = obj();
        while (System.nanoTime() < end) {
            if (Files.exists(store)) {
                last = customer(store).path("jobs").path(id);
                if (java.util.Set.of("visible", "suggested", "failed", "superseded", "review", "cancelled").contains(last.path("phase").asText())) return last;
            }
            Thread.sleep(30);
        }
        throw new AssertionError("unfinished " + id + ": " + last);
    }
    static ObjectNode send(String id, String text) { return obj("client_message_id", id, "conversation_id", "10", "text", text); }

    public static void main(String[] args) throws Exception {
        check(RoundScoreAgent.canonical(JSON.readTree("{\"points\":30}")).equals(RoundScoreAgent.canonical(JSON.readTree("{\"points\":30.0}"))), "equivalent numeric values canonicalize identically");
        Path temp = Files.createTempDirectory("round-score-harness-");
        Path store = temp.resolve("store.json");
        ObjectNode target = obj("repurchase_target_id", "T", "version_no", 1, "core_product_id", "P", "cycle_product_id", "P",
                "products", new JsonNode[]{obj("product_id", "P", "name", "测试商品", "specification", "1瓶")});
        ObjectNode profile = obj("profile_id", "p1", "customer_id", "1", "enterprise_id", "5", "version_no", 1,
                "ended_at", null, "repurchase_target_id", "T", "target_snapshot", target, "orders", new JsonNode[0]);
        ObjectNode ctx = obj("profile_id", "p1", "profile_version", 1, "analysis_revision", 0, "conversation_id", "10",
                "control_version", 1, "through_message_key", null);
        ArrayNode messages = JSON.createArrayNode();
        AtomicInteger seq = new AtomicInteger(), control = new AtomicInteger(1), summaryPatches = new AtomicInteger(),
                salesPosts = new AtomicInteger(), scoreCalls = new AtomicInteger(), replies = new AtomicInteger(), dynamicsGets = new AtomicInteger();
        AtomicBoolean rejectReply = new AtomicBoolean();
        AtomicReference<String> behavior = new AtomicReference<>("price");
        AtomicReference<String> receptionMode = new AtomicReference<>("AUTO");
        Map<String, JsonNode> receipts = new java.util.concurrent.ConcurrentHashMap<>();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", ex -> {
            try {
                String path = ex.getRequestURI().getPath(), method = ex.getRequestMethod();
                JsonNode body = method.equals("GET") ? obj() : JSON.readTree(ex.getRequestBody());
                JsonNode data = obj(); int status = 200;
                synchronized (profile) {
                    if (path.equals("/employee/me")) data = obj("user_id", "2", "enterprise_id", "5", "name", "员工");
                    else if (path.equals("/enterprise/current")) data = obj("enterprise_id", "5");
                    else if (path.equals("/customer/1")) data = obj("customer_id", "1", "enterprise_id", "5", "conversation_id", "10", "current_profile_id", "p1", "diseases", new String[0]);
                    else if (path.equals("/conversation/10")) data = obj("conversation_id", "10", "customer_id", "1", "reception_mode", receptionMode.get(), "control_version", control.get(), "last_message_seq", seq.get());
                    else if (path.equals("/customer-profile/p1")) {
                        if (method.equals("PATCH")) {
                            check(body.size() == 2 && body.has("emotion_summary"), "only emotion summary PATCH allowed");
                            check(body.path("expected_version").equals(profile.get("version_no")), "summary expected version");
                            summaryPatches.incrementAndGet();
                            profile.set("emotion_summary", body.path("emotion_summary"));
                            profile.put("version_no", profile.path("version_no").asInt() + 1);
                            ctx.set("profile_version", profile.get("version_no"));
                        }
                        data = profile.deepCopy();
                    } else if (path.equals("/conversation/messages/10")) {
                        ArrayNode reverse = JSON.createArrayNode();
                        for (int i = messages.size() - 1; i >= 0; i--) reverse.add(messages.get(i));
                        data = obj("items", reverse, "has_more", false);
                    } else if (path.equals("/conversation/message/sync")) {
                        if (body.path("sender_type").asInt() == 3 && rejectReply.get()) status = 503;
                        else {
                            String key = body.path("message_key").asText(); data = receipts.get(key);
                            if (data == null) {
                                int n = seq.incrementAndGet();
                                messages.add(obj("conversation_id", "10", "message_id", "m" + n, "message_key", key, "seq", n,
                                        "sender_type", body.path("sender_type"), "message_type", 1, "content", body.path("content"), "customer_profile_id", "p1"));
                                if (body.path("sender_type").asInt() == 1) ctx.put("through_message_key", key);
                                data = obj("conversation_id", "10", "message_id", "m" + n, "seq", n, "created", true, "customer_profile_id", "p1");
                                receipts.put(key, data);
                            }
                        }
                    } else if (path.equals("/customer/1/realtime-dynamics")) {
                        check(method.equals("GET"), "dynamics endpoint read-only"); dynamicsGets.incrementAndGet();
                        data = obj("profile_id", "p1", "sync_context", ctx.deepCopy(), "analysis_status", "STALE", "repurchase_target", target);
                    } else if (path.equals("/customer/realtime-dynamics/1")) {
                        salesPosts.incrementAndGet(); throw new AssertionError("score must not POST partial analysis");
                    } else if (path.contains("knowledge")) data = obj("items", new JsonNode[0], "total", 0);
                    else throw new AssertionError("unexpected upstream: " + method + " " + path);
                }
                byte[] bytes = obj("code", status, "data", data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
                ex.sendResponseHeaders(status, bytes.length); ex.getResponseBody().write(bytes);
            } catch (Throwable failure) { failure.printStackTrace(); ex.sendResponseHeaders(500, -1); }
            finally { ex.close(); }
        });
        server.start();
        Files.writeString(temp.resolve("auth.json"), obj("base_url", "http://127.0.0.1:" + server.getAddress().getPort()).toString());
        BusinessGateway gateway = new BusinessGateway(temp.resolve("auth.json"), "fixture-token", temp.resolve("receipts.json"));
        HarnessServer.ReplyRunner reply = (a, b, c, p) -> { replies.incrementAndGet(); return "本地测试回复"; };
        HarnessServer.ReplyRunner emotion = (a, b, c, p) -> {
            try { return obj("emotion_summary", obj("text", "平静", "evidence", JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message")), "confidence", .9, "response_guidance", "简短回应").toString(); }
            catch (Exception e) { throw new RuntimeException(e); }
        };
        HarnessServer.ReplyRunner purchase = (a, b, c, p) -> {
            try { return obj("purchase_intent_score", 20, "category", "consultation", "evidence", JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"), "response_guidance", "回应").toString(); }
            catch (Exception e) { throw new RuntimeException(e); }
        };
        RoundScoreAgent.Runner score = input -> {
            scoreCalls.incrementAndGet();
            check(input.path("binding").path("profile_version").asInt() == summaryPatches.get() + 1, "freeze after summary PATCH");
            check(input.path("target").path("repurchase_target_id").asText().equals("T") && input.path("orders").isArray(), "actual profile target/orders included");
            ObjectNode unhashed = input.deepCopy(); unhashed.remove("input_hash");
            check(input.path("input_hash").asText().equals(RoundScoreAgent.hash(RoundScoreAgent.canonical(unhashed))), "frozen canonical hash");
            String action = behavior.get();
            if (action.equals("invalid")) return "invalid score JSON";
            synchronized (profile) {
                if (action.equals("profile-conflict")) { profile.put("version_no", profile.path("version_no").asInt() + 1); ctx.set("profile_version", profile.get("version_no")); }
                if (action.equals("control-conflict")) { receptionMode.set("HUMAN"); ctx.put("control_version", control.incrementAndGet()); }
                if (action.equals("newer-message")) {
                    int n = seq.incrementAndGet(); ctx.put("through_message_key", "newer-customer");
                    messages.add(obj("conversation_id", "10", "message_id", "newer", "message_key", "newer-customer", "seq", n,
                            "sender_type", 1, "message_type", 1, "content", obj("text", "更新的消息"), "customer_profile_id", "p1"));
                }
            }
            if (action.equals("order-report")||action.equals("order-report-repeat")) {
                JsonNode evidence=JSON.createArrayNode().add(obj("message_key",input.path("current_message").path("message_key"),"quote",input.path("current_message").path("text")));
                ObjectNode fact=obj("name",RoundScoreContext.ORDER_REPORT,"fact","客户自述本次已下单","relationship",action.equals("order-report")?"新事实":"重复事实","evidence",evidence);
                if(action.equals("order-report"))fact.put("fact_key","当前目标商品的本次订单成交").putNull("related_fact_ref");
                else for(JsonNode prior:input.path("previous_ledger").path("facts"))if(prior.path("name").asText().equals(RoundScoreContext.ORDER_REPORT))fact.set("related_fact_ref",prior.get("id"));
                return obj("behaviors",new JsonNode[]{fact},"state_signals",new JsonNode[0]).toString();
            }
            if (!action.equals("price")) return obj("behaviors", new JsonNode[0], "state_signals", new JsonNode[0]).toString();
            JsonNode evidence = JSON.createArrayNode().add(obj("message_key", input.path("current_message").path("message_key"), "quote", "多少钱"));
            return obj("behaviors", new JsonNode[]{obj("name", "主动问价", "fact", "询问当前商品价格", "fact_key", "当前目标商品的本次购买决定", "relationship", "新事实", "related_fact_ref", null, "evidence", evidence)},
                    "state_signals", new JsonNode[0]).toString();
        };
        HarnessServer app = new HarnessServer(gateway, store, reply, emotion, purchase, null, null, score);
        try {
            ObjectNode first = send("first", "多少钱");
            JsonNode receipt = call(app, "POST", "customer-messages", first);
            JsonNode job = done(store, "first");
            check(job.path("phase").asText().equals("visible") && job.path("round_score_status").asText().equals("completed"), "score and reply complete: " + job);
            check(job.path("round_score_result").path("current_round_score").asDouble() == 61, "question about price reaches 61");
            check(job.path("analysis_persistence_status").asText().equals("skipped") && salesPosts.get() == 0, "local ledger only, no incomplete business replacement POST");
            JsonNode binding = job.path("round_score_binding");
            check(binding.path("original_request_id").asText().equals("first") && binding.path("through_message_seq").asInt() == 1
                    && binding.path("through_message_key").asText().startsWith("harness-web-1-")
                    && binding.path("profile_version").asInt() == 2 && binding.path("analysis_revision").asInt() == 0, "original identity/version frozen");
            check(job.path("round_score_input").isObject() && job.path("round_score_raw").isTextual() && customer(store).path("round_score_ledgers").size() == 1, "original input/raw/result and ledger durable");
            JsonNode snapshot = gateway.roundScoreSnapshot("1", "10", "first", 1, "p1", "多少钱");
            check(snapshot.equals(gateway.roundScoreSnapshot("1", "10", "first", 1, "p1", "多少钱")) && snapshot.equals(job.path("round_score_snapshot")), "read-only repeated snapshot stable");
            check(summaryPatches.get() == 1 && dynamicsGets.get() >= 6, "snapshot readback does not patch profile");
            check(call(app, "POST", "customer-messages", first).equals(receipt) && scoreCalls.get() == 1, "duplicate never re-runs score");
            JsonNode ledger = customer(store).path("round_score_ledgers").deepCopy();

            behavior.set("invalid");
            call(app, "POST", "customer-messages", send("invalid", "继续了解")); job = done(store, "invalid");
            check(job.path("round_score_status").asText().equals("failed") && job.path("round_score_raw").asText().equals("invalid score JSON"), "failure raw retained");
            check(job.path("phase").asText().equals("visible") && customer(store).path("round_score_ledgers").equals(ledger), "scoring failure keeps ledger and reply proceeds");
            call(app, "POST", "customer-messages", send("invalid", "继续了解")); check(scoreCalls.get() == 2, "failed duplicate not retried");

            behavior.set("empty"); rejectReply.set(true);
            call(app, "POST", "customer-messages", send("recover", "收到")); job = done(store, "recover");
            check(job.path("phase").asText().equals("failed") && job.path("round_score_status").asText().equals("completed"), "actual reply sync failure retains completed score");
            int before = scoreCalls.get(), replyBefore = replies.get();
            app.shutdown(); app = new HarnessServer(gateway, store, reply, emotion, purchase, null, null, score);
            check(call(app, "POST", "customer-messages", first).equals(receipt) && scoreCalls.get() == before, "restart duplicate no replay");
            rejectReply.set(false);
            check(scoreCalls.get() == before && replies.get() == replyBefore, "restart reads the original failed result without score or reply replay");

            behavior.set("order-report");
            ObjectNode reportMessage=send("order-report","我已经下单了");
            JsonNode reportReceipt=call(app,"POST","customer-messages",reportMessage);job=done(store,"order-report");
            check(job.path("round_score_result").path("current_round_score").asInt()==81&&job.path("round_score_result").path("current_stage").asText().equals("LV5"),"current customer self-report reaches LV5 without an order record");
            check(job.path("round_score_input").path("orders").isEmpty()&&job.path("round_score_result").path("analysis").path("behaviors").get(0).path("name").asText().equals(RoundScoreContext.ORDER_REPORT),"source is retained as customer report");
            int reportCalls=scoreCalls.get();
            check(call(app,"POST","customer-messages",reportMessage).equals(reportReceipt)&&scoreCalls.get()==reportCalls,"self-report request is idempotent");
            behavior.set("order-report-repeat");call(app,"POST","customer-messages",send("order-report-repeat","已经付款了"));job=done(store,"order-report-repeat");
            check(job.path("round_score_result").path("current_round_score").asInt()==81&&job.path("round_score_result").path("score_changes").isEmpty(),"same completion reported in a later message does not score twice");
            reportCalls=scoreCalls.get();app.shutdown();app=new HarnessServer(gateway,store,reply,emotion,purchase,null,null,score);
            check(call(app,"POST","customer-messages",reportMessage).equals(reportReceipt)&&scoreCalls.get()==reportCalls,"restart reuses original self-report receipt");

            for (String conflict : new String[]{"profile-conflict", "control-conflict", "newer-message"}) {
                ledger = customer(store).path("round_score_ledgers").deepCopy();
                behavior.set(conflict);
                int conflictCallsBefore = scoreCalls.get();
                call(app, "POST", "customer-messages", send(conflict, "测试版本变化")); job = done(store, conflict);
                check(scoreCalls.get() == conflictCallsBefore + 1 && job.has("round_score_candidate"), "conflict occurs after semantic call: " + conflict);
                if(conflict.equals("control-conflict")) {
                    check(job.path("phase").asText().equals("suggested")&&!job.path("auto_delivery_allowed").asBoolean(),"human takeover retains internal suggestion without automatic delivery");
                    check(job.path("round_score_status").asText().equals("completed")&&job.path("round_score_result").path("current_round_score").asInt()==81,"reception-only change preserves completed score");
                    continue;
                }
                check(!job.has("round_score_result") && !job.path("round_score_status").asText().equals("completed"), "stale result rejected: " + conflict);
                check(customer(store).path("round_score_ledgers").equals(ledger), "stale result must not commit ledger: " + conflict);
                if (conflict.equals("profile-conflict")) synchronized (profile) { // Next fixture still has one version per summary PATCH.
                    profile.put("version_no", profile.path("version_no").asInt() - 1); ctx.set("profile_version", profile.get("version_no"));
                }
            }
            check(salesPosts.get() == 0, "all score paths prohibit independent business POST");
            System.out.println("RoundScoreHarnessContractCheck passed: price 61, customer-reported order 81/LV5, summary-before-freeze, stable snapshots/hash/original identity, durable ledger, duplicate/restart/reply recovery, failure isolation, and profile/control/new-message conflicts without business score POST.");
        } finally { app.shutdown(); server.stop(0); }
    }
}
