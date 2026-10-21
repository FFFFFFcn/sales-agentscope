package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.*;
import java.util.*;

/** Pure decimal scoring over persisted facts; no model, remote reads, or writes. */
final class RoundScoreCalculator {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final Map<String,BigDecimal> POINTS=new LinkedHashMap<>();
    static {
        String[] names={"补充使用信息","咨询商品知识","认可商品价值","成交前正向体验","告知余量","主动问价","明确购买","推进购买细节",RoundScoreContext.ORDER_REPORT,"有效支付订单","成交后正向体验","效果问题","价格顾虑","暂缓或取消购买","信任拒绝","拒绝营销","使用不适"};
        String[] values={"3","10","20","30","5","30","40","10","20","20","5","-20","-5","-1.5","-40","-40","-40"};
        for(int i=0;i<names.length;i++)POINTS.put(names[i],new BigDecimal(values[i]));
    }
    private RoundScoreCalculator() {}

    /** Creation is a deterministic baseline, not a fabricated conversation round. */
    static ObjectNode initializeScore(JsonNode snapshot) throws IOException {
        Instant current=time(snapshot.path("now").asText());
        if(current==null)throw new IOException("score_now_invalid");
        BigDecimal initial=initialize(snapshot,current);
        ObjectNode ledger=JSON.createObjectNode();
        ledger.put("rule_version",snapshot.path("rule_version").asText(RoundScoreContext.RULE_VERSION));
        ledger.set("binding",snapshot.path("binding").deepCopy());
        ledger.put("initial_score",initial).put("initial_stage",stage(initial))
                .put("current_round_score",initial).put("current_stage",stage(initial));
        ledger.putArray("facts");ledger.putArray("rounds");ledger.putArray("active_constraints");
        ObjectNode result=JSON.createObjectNode();
        result.put("initial_score",initial).put("initial_stage",stage(initial)).put("previous_score",initial)
                .put("current_round_score",initial).put("current_stage",stage(initial));
        result.putArray("score_changes");result.set("ledger",ledger);
        return result;
    }

    static ObjectNode calculate(JsonNode previousLedger,JsonNode analysis,JsonNode snapshot,String requestId) throws IOException {
        if(requestId==null||requestId.isBlank())throw new IOException("score_request_missing");
        Instant now=time(snapshot.path("now").asText());
        if(now==null)throw new IOException("score_now_invalid");
        String ruleVersion=snapshot.path("rule_version").asText(RoundScoreContext.RULE_VERSION);
        if(ruleVersion.isBlank())throw new IOException("score_rule_version_missing");
        ObjectNode ledger;
        if(previousLedger!=null&&previousLedger.isObject()&&previousLedger.has("initial_score")) {
            ledger=previousLedger.deepCopy();
            for(String key:List.of("scope","enterprise_id","account_id","customer_id","profile_id","target_id","target_hash","conversation_id"))if(!ledger.path("binding").path(key).equals(snapshot.path("binding").path(key)))throw new IOException("score_binding_conflict:"+key);
            for(JsonNode r:ledger.path("rounds"))if(requestId.equals(r.path("request_id").asText())) {
                if(!r.path("analysis").equals(analysis)||!r.path("input_hash").asText().equals(inputHash(snapshot)))throw new IOException("score_request_conflict");
                ObjectNode saved=r.path("result").deepCopy();saved.set("ledger",ledger);return saved;
            }
            if(!ruleVersion.equals(ledger.path("rule_version").asText())
                    &&!(ruleVersion.equals(RoundScoreContext.RULE_VERSION)&&ledger.path("rule_version").asText().equals(RoundScoreContext.LEGACY_RULE_VERSION)))throw new IOException("score_rule_version_conflict");
            // v2 adds customer-reported completion; existing facts and original round receipts stay intact.
            ledger.put("rule_version",ruleVersion);
        } else {
            ledger=JSON.createObjectNode();ledger.put("rule_version",ruleVersion);ledger.set("binding",snapshot.path("binding").deepCopy());
            BigDecimal initial=initialize(snapshot,now);
            ledger.put("initial_score",initial);ledger.put("initial_stage",stage(initial));
            ledger.putArray("facts");ledger.putArray("rounds");
        }
        BigDecimal previous=decimal(ledger.path("current_round_score"),decimal(ledger.path("initial_score"),BigDecimal.ZERO));
        ArrayNode facts=(ArrayNode)ledger.path("facts"),rounds=(ArrayNode)ledger.path("rounds");
        ObjectNode round=JSON.createObjectNode();round.put("request_id",requestId);round.set("analysis",analysis.deepCopy());round.put("input_hash",inputHash(snapshot));ObjectNode replaySnapshot=JSON.createObjectNode();for(String field:List.of("now","waits","orders","target","binding","verified_task_orders"))if(snapshot.has(field))replaySnapshot.set(field,snapshot.get(field).deepCopy());round.set("snapshot",replaySnapshot);ArrayNode ids=round.putArray("fact_ids");
        int index=0;
        for(JsonNode b:analysis.path("behaviors")) {
            String name=b.path("name").asText(),key=b.path("fact_key").asText(),relation=b.path("relationship").asText();
            if(!POINTS.containsKey(name)||key.isBlank())throw new IOException("score_behavior_invalid");
            if(name.equals("有效支付订单"))continue; // Only independently supplied task-order records authorize payment.
            JsonNode related=find(facts,b.path("related_fact_ref").asText());
            if((relation.equals("升级事实")||relation.equals("纠正事实"))&&related==null)throw new IOException("score_related_fact_missing");
            if(relation.equals("重复事实"))continue;
            if(!Set.of("新事实","升级事实","纠正事实").contains(relation))throw new IOException("score_relationship_invalid");
            if(name.equals(RoundScoreContext.ORDER_REPORT)&&!relation.equals("纠正事实")&&!hasUpgrade(analysis,b))throw new IOException("score_order_report_upgrade_missing");
            String root=related==null?null:related.path("root_id").asText(related.path("id").asText());
            if(name.equals(RoundScoreContext.ORDER_REPORT)&&related!=null&&!related.path("name").asText().equals(name))throw new IOException("score_order_report_fact_ref");
            if(relation.equals("纠正事实")) {
                if(name.equals(RoundScoreContext.ORDER_REPORT)) {
                    for(JsonNode f:facts)if(f.path("root_id").asText().equals(root)&&f.path("name").asText().equals(name))((ObjectNode)f).put("active",false);
                    continue; // A retracted self-report removes its award/floor; it never cancels a verified order.
                }
                for(JsonNode f:facts)if(f.path("root_id").asText().equals(root))((ObjectNode)f).put("active",false);
                // Information corrections update the fact without awarding another information increment.
                if(Set.of("补充使用信息","告知余量").contains(name)&&related.path("name").asText().equals(name)) {
                    ((ObjectNode)related).put("active",true).put("fact",b.path("fact").asText());ObjectNode corrected=(ObjectNode)related;if(!corrected.has("original_evidence"))corrected.set("original_evidence",related.path("evidence").deepCopy());corrected.withArray("corrections").add(b.deepCopy());corrected.set("current_evidence",b.path("evidence").deepCopy());continue;
                }
                root=null;
            }
            if(name.equals(RoundScoreContext.ORDER_REPORT)) {
                boolean alreadyReported=false;
                for(JsonNode f:facts)if(f.path("active").asBoolean()&&f.path("name").asText().equals(name)){alreadyReported=true;break;}
                if(alreadyReported)continue;
            }
            JsonNode same=null;
            for(JsonNode f:facts)if(f.path("active").asBoolean()&&f.path("fact_key").asText().equals(key)){same=f;break;}
            if(same!=null&&root==null)root=same.path("root_id").asText();
            if(same!=null&&same.path("name").asText().equals(name))continue;
            if(root!=null) {
                JsonNode rootFact=find(facts,root);
                if(rootFact!=null&&!compatible(rootFact.path("name").asText(),name))throw new IOException("score_incompatible_fact_upgrade");
            }
            String id=requestId+":"+(index++);
            ObjectNode f=JSON.createObjectNode();f.put("id",id).put("root_id",root==null?id:root).put("name",name).put("fact_key",key).put("fact",b.path("fact").asText()).put("points",POINTS.get(name)).put("active",true);
            f.set("evidence",b.path("evidence").deepCopy());facts.add(f);ids.add(id);
        }
        // An explicit willingness signal has no arithmetic award, but needs a durable fact for deduplication.
        for(JsonNode signal:analysis.path("upgrade_signals"))if(signal.path("name").asText().equals("愿意了解")) {
            String key="愿意了解当前目标";boolean exists=false;
            for(JsonNode f:facts)if(f.path("active").asBoolean()&&f.path("fact_key").asText().equals(key))exists=true;
            boolean revoked=false;
            for(JsonNode constraint:ledger.path("active_constraints"))if(Set.of("拒绝产品","不再了解").contains(constraint.asText()))revoked=true;
            if(exists&&!revoked)continue;
            String id=requestId+":"+(index++);ObjectNode f=JSON.createObjectNode();
            f.put("id",id).put("root_id",id).put("name","愿意了解").put("fact_key",key).put("fact","明确愿意进一步了解当前目标").put("points",0).put("active",true);
            f.set("evidence",signal.path("evidence").deepCopy());facts.add(f);ids.add(id);
        }
        for(JsonNode order:snapshot.path("verified_task_orders"))if(validTaskOrder(order,snapshot.path("binding"),snapshot.path("target"))) {
            String key="支付订单:"+order.path("source_scope").asText()+":"+order.path("order_id").asText();
            boolean exists=false;for(JsonNode f:facts)if(f.path("fact_key").asText().equals(key))exists=true;
            if(exists)continue;
            String id=requestId+":"+(index++);ObjectNode f=JSON.createObjectNode();f.put("id",id).put("root_id",id).put("name","有效支付订单").put("fact_key",key).put("points",20).put("active",true);f.set("order_evidence",order.deepCopy());facts.add(f);ids.add(id);
        }
        rounds.add(round);
        Replay replay=replay(ledger);ledger.put("current_round_score",replay.score).put("current_stage",stage(replay.score));ledger.set("active_constraints",replay.constraints);
        ObjectNode result=JSON.createObjectNode();result.put("initial_score",ledger.path("initial_score").decimalValue()).put("initial_stage",ledger.path("initial_stage").asText()).put("previous_score",previous).put("current_round_score",replay.score).put("current_stage",stage(replay.score));
        result.set("score_changes",replay.changes);result.set("upgrade_assessment",replay.upgrade);result.set("downgrade_assessment",replay.downgrade);
        // Stored response deliberately omits ledger to avoid recursive ledger growth.
        round.set("result",result.deepCopy());result.set("ledger",ledger);return result;
    }

    private record Replay(BigDecimal score,ArrayNode constraints,ArrayNode changes,ObjectNode upgrade,ObjectNode downgrade) {}
    private static Replay replay(ObjectNode ledger) throws IOException {
        BigDecimal score=ledger.path("initial_score").decimalValue();
        Map<String,BigDecimal> granted=new HashMap<>();Set<String> constraints=new LinkedHashSet<>();
        boolean recognition=score.compareTo(new BigDecimal("41"))>=0,interest=score.compareTo(new BigDecimal("21"))>=0,purchase=score.compareTo(new BigDecimal("61"))>=0;
        boolean reportedSettlement=false,verifiedSettlement=false;
        Map<String,BigDecimal> waitCharged=new HashMap<>(),waitReturned=new HashMap<>();
        ArrayNode changes=JSON.createArrayNode();ObjectNode upgrade=JSON.createObjectNode(),downgrade=JSON.createObjectNode();
        for(JsonNode round:ledger.path("rounds")) {
            changes=JSON.createArrayNode();upgrade=JSON.createObjectNode();downgrade=JSON.createObjectNode();
            BigDecimal positive=BigDecimal.ZERO,negative=BigDecimal.ZERO;int gate=1;boolean recognitionThisRound=false;
            Set<String> names=new HashSet<>();
            boolean purchaseThisRound=false;for(JsonNode id:round.path("fact_ids")){JsonNode fact=find(ledger.path("facts"),id.asText());if(fact!=null&&fact.path("active").asBoolean()&&Set.of("主动问价","明确购买").contains(fact.path("name").asText()))purchaseThisRound=true;}
            for(JsonNode id:round.path("fact_ids")) {
                JsonNode f=find(ledger.path("facts"),id.asText());if(f==null||!f.path("active").asBoolean())continue;
                String root=f.path("root_id").asText(),name=f.path("name").asText();
                if(name.equals("愿意了解")){gate=Math.max(gate,2);continue;}
                if(name.equals("推进购买细节")&&!purchase&&!purchaseThisRound)continue;BigDecimal value=f.path("points").decimalValue(),old=granted.getOrDefault(root,BigDecimal.ZERO);
                BigDecimal delta;
                if(value.signum()<0) {if(old.signum()>0)throw new IOException("score_fact_sign_conflict");delta=value.min(old).subtract(old);}
                else {if(old.signum()<0)throw new IOException("score_fact_sign_conflict");delta=value.max(old).subtract(old);}
                if(delta.signum()==0)continue;
                granted.put(root,old.add(delta));
                if(delta.signum()>0&&name.equals(RoundScoreContext.ORDER_REPORT)) {
                    if(reportedSettlement||verifiedSettlement)delta=BigDecimal.ZERO;
                    reportedSettlement=true;
                } else if(delta.signum()>0&&name.equals("有效支付订单")) {
                    if(!verifiedSettlement&&reportedSettlement)delta=BigDecimal.ZERO;
                    verifiedSettlement=true;
                }
                if(delta.signum()==0)continue;
                names.add(name);
                ObjectNode change=changes.addObject();change.put("name",name).put("fact_id",f.path("id").asText()).put("points",delta);
                if(delta.signum()>0){positive=positive.add(delta);if(name.equals("有效支付订单")||hasUpgrade(round.path("analysis"),f)){int factGate=gate(name);gate=Math.max(gate,factGate);if(factGate==3)recognitionThisRound=true;}}else negative=negative.add(delta);
            }
            // Restrictions are retained until a new explicit, evidenced signal releases them.
            if(gate>=2)interest=true;
            if(gate>=4)purchase=true;
            if(recognitionThisRound)recognition=true;
            if(gate>=4){constraints.remove("暂缓或取消购买");constraints.remove("拒绝产品");constraints.remove("不再了解");constraints.remove("信任拒绝");}
            else if(gate==3){constraints.remove("信任拒绝");constraints.remove("拒绝产品");constraints.remove("不再了解");}
            else if(gate==2){constraints.remove("拒绝产品");constraints.remove("不再了解");}
            Set<String> signalNames=new HashSet<>(names);
            for(JsonNode s:round.path("analysis").path("downgrade_signals"))if(!invalidatedEvidence(s,ledger.path("facts")))signalNames.add(s.path("name").asText());
            if(signalNames.contains("恢复营销"))constraints.remove("拒绝营销");
            if(signalNames.contains("不适解除"))constraints.remove("使用不适");
            if(signalNames.contains("撤销价值认可")){recognition=false;constraints.add("撤销价值认可");}
            else if(recognitionThisRound)constraints.remove("撤销价值认可");
            for(String n:List.of("暂缓或取消购买","信任拒绝","拒绝营销","使用不适","拒绝产品","不再了解"))if(signalNames.contains(n))constraints.add(n);
            if(signalNames.contains("信任拒绝")){recognition=false;purchase=false;}
            if(signalNames.contains("暂缓或取消购买"))purchase=false;
            if(signalNames.contains("拒绝产品")||signalNames.contains("不再了解")){recognition=false;interest=false;purchase=false;}
            // Same-round cancellation invalidates the purchase gate and its positive purchase events.
            if(signalNames.contains("暂缓或取消购买")||signalNames.contains("拒绝产品")||signalNames.contains("不再了解")) {
                for(JsonNode c:changes)if(Set.of("主动问价","明确购买","推进购买细节").contains(c.path("name").asText())){positive=positive.subtract(c.path("points").decimalValue());((ObjectNode)c).put("points",0).put("suppressed_by","本轮最终撤回购买");JsonNode suppressed=find(ledger.path("facts"),c.path("fact_id").asText());if(suppressed!=null)granted.remove(suppressed.path("root_id").asText());}
                if(gate==4)gate=1;
            }
            int current=level(score),allowed=Math.max(current,gate);BigDecimal cap=upper(allowed).max(score);
            score=score.add(positive).min(cap);
            if(gate>1)score=score.max(lower(gate));
            upgrade.put("matched_level","LV"+gate).put("floor",gate>1?lower(gate):BigDecimal.ZERO).put("score_cap",cap);
            score=clamp(score.add(negative));
            JsonNode snap=round.path("snapshot");Instant now=time(snap.path("now").asText());
            for(JsonNode wait:snap.path("waits")) {
                String id=wait.path("id").asText(),type=wait.path("type").asText();Instant sent=time(wait.path("sent_at").asText());
                JsonNode proof=wait.path("receipt_proof");
                if(id.isBlank()||!Set.of("reply","payment").contains(type)||!wait.path("purchase_confirmed").asBoolean()||sent==null||!(proof.path("readback_visible").asBoolean()||proof.path("delivered").asBoolean()))continue;
                Instant start=sent,agreed=time(wait.path("agreed_at").asText());if(agreed!=null&&agreed.isAfter(start))start=agreed;
                Instant end=now,stop=time(wait.path("end_at").asText()),reply=time(wait.path("replied_at").asText());if(stop!=null&&stop.isBefore(end))end=stop;if(type.equals("reply")&&reply!=null&&reply.isBefore(end))end=reply;
                long hours=Math.max(0,Duration.between(start,end).toHours());long[] thresholds={24,72,168,360,720,1440};int[] deductions={3,7,10,20,20,20};BigDecimal due=BigDecimal.ZERO;for(int i=0;i<thresholds.length;i++)if(hours>=thresholds[i])due=due.add(BigDecimal.valueOf(deductions[i]));
                BigDecimal charged=waitCharged.getOrDefault(id,BigDecimal.ZERO),delta=due.subtract(charged).max(BigDecimal.ZERO),actual=delta.min(score);score=score.subtract(actual);waitCharged.put(id,due);
                // Actual charged value is persisted separately from elapsed node consumption.
                String actualKey=id+":actual";waitCharged.put(actualKey,waitCharged.getOrDefault(actualKey,BigDecimal.ZERO).add(actual));
                if(actual.signum()!=0)changes.addObject().put("name","等待时间扣分").put("wait_id",id).put("points",actual.negate());
                if(type.equals("reply")&&reply!=null&&!reply.isAfter(now)) {
                    BigDecimal refund=waitCharged.getOrDefault(actualKey,BigDecimal.ZERO).divide(BigDecimal.valueOf(2)),already=waitReturned.getOrDefault(id,BigDecimal.ZERO),add=refund.subtract(already).max(BigDecimal.ZERO);
                    if(add.signum()>0){BigDecimal before=score;score=score.add(add).min(new BigDecimal("80")).max(before);changes.addObject().put("name","回复返还时间扣分").put("wait_id",id).put("points",score.subtract(before));}waitReturned.put(id,refund);
                }
            }
            BigDecimal restriction=new BigDecimal("100");
            for(String c:constraints)restriction=restriction.min(switch(c){case "拒绝营销","拒绝产品","不再了解"->new BigDecimal("20");case "信任拒绝"->new BigDecimal("40");case "使用不适","撤销价值认可"->new BigDecimal("60");case "暂缓或取消购买"->new BigDecimal(recognition?"60":interest?"40":"20");default->new BigDecimal("100");});
            score=clamp(score.min(restriction));downgrade.put("score_cap",restriction);ArrayNode reasons=downgrade.putArray("reasons");constraints.forEach(reasons::add);
        }
        ArrayNode active=JSON.createArrayNode();constraints.forEach(active::add);return new Replay(score,active,changes,upgrade,downgrade);
    }

    private static BigDecimal initialize(JsonNode snapshot,Instant now) {
        List<JsonNode> orders=new ArrayList<>();for(JsonNode o:snapshot.path("orders"))orders.add(o);
        if(orders.isEmpty())return BigDecimal.ZERO;
        orders.removeIf(o->time(o.path("paid_at").asText())==null);
        orders.sort(Comparator.<JsonNode,Instant>comparing(o->time(o.path("paid_at").asText())).reversed().thenComparing(o->o.path("source_scope").asText()).thenComparing(o->o.path("order_id").asText()));
        if(orders.isEmpty())return new BigDecimal("41");JsonNode order=orders.get(0);Instant received=time(order.path("received_at").asText());
        if(received==null||received.isAfter(now))return new BigDecimal("41");
        String product=snapshot.path("target").path("cycle_product_id").asText();List<JsonNode> lines=new ArrayList<>();for(JsonNode line:order.path("products"))lines.add(line);
        if(product.isBlank()) {Set<String> products=new LinkedHashSet<>();for(JsonNode p:snapshot.path("target").path("products")){String id=p.isTextual()?p.asText():p.path("product_id").asText();if(!id.isBlank())products.add(id);}if(products.size()==1)product=products.iterator().next();else if(lines.size()==1)product=lines.get(0).path("product_id").asText();}
        if(product.isBlank())return new BigDecimal("41");BigDecimal quantity=BigDecimal.ZERO;boolean found=false;
        for(JsonNode line:lines)if(product.equals(line.path("product_id").asText())){BigDecimal q=decimal(line.path("quantity"),null);if(q==null||q.signum()<=0)return new BigDecimal("41");quantity=quantity.add(q);found=true;}
        if(!found)return new BigDecimal("41");
        try {long days=quantity.multiply(BigDecimal.valueOf(2)).setScale(0,RoundingMode.CEILING).longValueExact();return now.isBefore(received.plus(Duration.ofDays(days)))?new BigDecimal("61"):new BigDecimal("41");}catch(ArithmeticException|DateTimeException e){return new BigDecimal("41");}
    }
    private static boolean validTaskOrder(JsonNode o,JsonNode b,JsonNode target) {
        if(!o.path("valid").asBoolean()||!o.path("paid").asBoolean()||o.path("order_id").asText().isBlank())return false;
        for(String key:List.of("customer_id","profile_id","target_hash","task_id"))if(b.path(key).asText().isBlank()||!b.path(key).asText().equals(o.path(key).asText()))return false;
        String product=o.path("product_id").asText();if(product.isBlank())return false;
        if(product.equals(target.path("cycle_product_id").asText()))return true;
        for(JsonNode p:target.path("products"))if(product.equals(p.isTextual()?p.asText():p.path("product_id").asText()))return true;
        return false;
    }
    private static String inputHash(JsonNode snapshot) {return snapshot.path("input_hash").asText().isBlank()?RoundScoreAgent.hash(RoundScoreAgent.canonical(snapshot)):snapshot.path("input_hash").asText();}
    private static boolean hasUpgrade(JsonNode analysis,JsonNode fact) {
        for(JsonNode signal:analysis.path("upgrade_signals"))if(signal.path("name").asText().equals(fact.path("name").asText())&&signal.path("evidence").equals(fact.path("evidence"))&&signal.path("level").asText().equals("LV"+gate(fact.path("name").asText())))return true;
        return false;
    }
    private static boolean invalidatedEvidence(JsonNode signal,JsonNode facts) {
        boolean invalid=false,active=false;
        for(JsonNode f:facts)for(JsonNode e:f.path("evidence"))for(JsonNode se:signal.path("evidence"))if(e.equals(se)){if(f.path("active").asBoolean())active=true;else invalid=true;}
        return invalid&&!active;
    }
    private static boolean compatible(String a,String b) {return a.equals(b)||group(a).equals(group(b));}
    private static String group(String s){if(Set.of("主动问价","明确购买","推进购买细节").contains(s))return "购买";if(Set.of("补充使用信息","告知余量").contains(s))return "资料";if(Set.of("认可商品价值","成交前正向体验","成交后正向体验").contains(s))return "体验";if(POINTS.containsKey(s)&&POINTS.get(s).signum()<0)return "顾虑";return s;}
    private static int gate(String name){return switch(name){case "咨询商品知识"->2;case "认可商品价值","成交前正向体验","成交后正向体验"->3;case "主动问价","明确购买","推进购买细节"->4;case RoundScoreContext.ORDER_REPORT,"有效支付订单"->5;default->1;};}
    private static JsonNode find(JsonNode facts,String id){if(id==null||id.isBlank())return null;for(JsonNode f:facts)if(f.path("id").asText().equals(id))return f;return null;}
    private static BigDecimal decimal(JsonNode value,BigDecimal fallback){try{return value.isNumber()||value.isTextual()?new BigDecimal(value.asText()):fallback;}catch(NumberFormatException e){return fallback;}}
    private static Instant time(String text){try{return Instant.parse(text);}catch(Exception e){try{return OffsetDateTime.parse(text).toInstant();}catch(Exception x){try{return LocalDate.parse(text).atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant();}catch(Exception y){return null;}}}}
    private static BigDecimal clamp(BigDecimal x){return x.max(BigDecimal.ZERO).min(new BigDecimal("100"));}
    private static int level(BigDecimal s){if(s.compareTo(new BigDecimal("81"))>=0)return 5;if(s.compareTo(new BigDecimal("61"))>=0)return 4;if(s.compareTo(new BigDecimal("41"))>=0)return 3;if(s.compareTo(new BigDecimal("21"))>=0)return 2;return 1;}
    private static String stage(BigDecimal s){return "LV"+level(s);}
    private static BigDecimal lower(int level){return BigDecimal.valueOf(level==1?0:(level-1)*20+1);}
    private static BigDecimal upper(int level){return BigDecimal.valueOf(level*20);}
}
