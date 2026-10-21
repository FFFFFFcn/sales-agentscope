package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import java.math.BigDecimal;

/** Offline score fixtures; never invokes a model, upstream, or service. */
public final class RoundScoreCalculatorContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static int checks;
    public static void main(String[] args)throws Exception {
        ObjectNode s=snapshot();score(null,empty(),s,"a","0");
        ObjectNode noGate=behavior("主动问价","没有门槛");noGate.withArray("upgrade_signals").removeAll();score(null,noGate,s,"a","20");
        ObjectNode willing=empty();willing.withArray("upgrade_signals").addObject().put("name","愿意了解").put("level","LV2").putArray("evidence");score(null,willing,s,"a","21");
        ObjectNode understood=score(null,willing,s,"willing-first","21");
        ObjectNode disappointed=score(understood.path("ledger"),behavior("效果问题","没有改善"),s,"willing-negative","1");
        score(disappointed.path("ledger"),willing,s,"willing-repeat","1");
        ObjectNode stopped=empty();stopped.withArray("downgrade_signals").addObject().put("name","不再了解").putArray("evidence");
        ObjectNode noInterest=score(understood.path("ledger"),stopped,s,"willing-revoked","20");
        ObjectNode restoredInterest=score(noInterest.path("ledger"),willing,s,"willing-restored","21");
        score(restoredInterest.path("ledger"),behavior("效果问题","另一次效果问题"),s,"restored-negative","1");
        ObjectNode recognizedAndAsked=behavior("认可商品价值","认可适配");
        ObjectNode asked=behavior("主动问价","购买报价");
        recognizedAndAsked.withArray("behaviors").add(asked.path("behaviors").get(0));
        recognizedAndAsked.withArray("upgrade_signals").add(asked.path("upgrade_signals").get(0));
        ObjectNode combined=score(null,recognizedAndAsked,s,"recognize-and-ask","61");
        score(combined.path("ledger"),behavior("暂缓或取消购买","稍后购买"),s,"pause-recognized","59.5");
        score(null,behavior("补充使用信息","时长"),s,"a","3");
        score(null,behavior("咨询商品知识","用法"),s,"a","21");
        score(null,behavior("认可商品价值","认可"),s,"a","41");
        ObjectNode ask=score(null,behavior("主动问价","价格"),s,"a","61");
        score(ask.path("ledger"),behavior("主动问价","价格"),s,"b","61");
        assertTrue(ask.path("ledger").path("rule_version").asText().equals(RoundScoreContext.RULE_VERSION),"persisted business rule version");
        ObjectNode changedRules=s.deepCopy();changedRules.put("rule_version","different-business-version");
        try{RoundScoreCalculator.calculate(ask.path("ledger"),empty(),changedRules,"rules-change");throw new AssertionError("rule version conflict");}catch(java.io.IOException expected){assertTrue(expected.getMessage().equals("score_rule_version_conflict"),"rule version mismatch rejected");}
        ObjectNode upgrade=behavior("明确购买","价格");((ObjectNode)upgrade.path("behaviors").get(0)).put("relationship","升级事实").put("related_fact_ref","a:0");
        ObjectNode bought=score(ask.path("ledger"),upgrade,s,"b","71");
        ObjectNode nested=s.deepCopy();nested.set("previous_ledger",ask.path("ledger"));nested.putArray("messages").addObject().put("content","large input");ObjectNode bounded=score(ask.path("ledger"),empty(),nested,"bounded","61");JsonNode stored=bounded.path("ledger").path("rounds").get(1).path("snapshot");assertTrue(!stored.has("previous_ledger")&&!stored.has("messages"),"bounded replay snapshot");
        ObjectNode revised=s.deepCopy();((ObjectNode)revised.path("binding")).put("profile_version",99).put("request_id","new");score(ask.path("ledger"),empty(),revised,"version-change","61");
        score(ask.path("ledger"),behavior("价格顾虑","贵"),s,"b","56");
        score(ask.path("ledger"),behavior("暂缓或取消购买","暂缓"),s,"b","40");
        score(null,behavior("推进购买细节","配送"),s,"a","0");
        ObjectNode cancel=behavior("主动问价","价格");((ArrayNode)cancel.path("behaviors")).add(behavior("暂缓或取消购买","取消").path("behaviors").get(0));score(null,cancel,s,"a","0");
        ObjectNode corrected=behavior("补充使用信息","修正");((ObjectNode)corrected.path("behaviors").get(0)).put("relationship","纠正事实").put("related_fact_ref","a:0");
        score(bought.path("ledger"),corrected,s,"c","3");
        ObjectNode repeat=score(ask.path("ledger"),behavior("主动问价","价格"),s,"a","61");assertTrue(repeat.has("ledger"),"replay contains ledger");
        try{RoundScoreCalculator.calculate(ask.path("ledger"),empty(),s,"a");throw new AssertionError("request conflict");}catch(java.io.IOException expected){checks++;}
        ObjectNode order=order("2026-10-13T00:00:00Z","2026-10-13T00:00:00Z","2");s.withArray("orders").add(order);score(null,empty(),s,"a","61");
        s.put("now","2026-10-17T00:00:00Z");score(null,empty(),s,"a","41");
        s.put("now","2026-10-14T00:00:00Z");s.withArray("orders").add(order("2026-10-14T00:00:00Z",null,"2"));score(null,empty(),s,"a","41");
        s=snapshot();s.withArray("orders").add(order);s.withArray("orders").add(order("2026-09-01T00:00:00Z","2026-09-01T00:00:00Z","100"));score(null,empty(),s,"a","61");
        ((ObjectNode)order.path("products").get(0)).put("quantity","1.1");s=snapshot();s.withArray("orders").add(order);s.put("now","2026-10-16T00:00:00Z");score(null,empty(),s,"a","41"); // ceiling 2.2 = 3 days, exact end
        s=snapshot();s.withArray("orders").add(order("invalid","2026-10-13T00:00:00Z","2"));score(null,empty(),s,"a","41");
        s=snapshot();ObjectNode high=snapshot();high.withArray("orders").add(order("2026-10-13T00:00:00Z","2026-10-13T00:00:00Z","2"));
        ObjectNode init=score(null,empty(),high,"a","61");score(init.path("ledger"),behavior("暂缓或取消购买","暂缓"),high,"b","59.5");
        ObjectNode marketing=score(ask.path("ledger"),behavior("拒绝营销","拒绝"),s,"b","20");score(marketing.path("ledger"),behavior("主动问价","新价格"),s,"c","20");
        ObjectNode restore=behavior("主动问价","另一价格");restore.withArray("downgrade_signals").addObject().put("name","恢复营销").putArray("evidence");score(marketing.path("ledger"),restore,s,"c","61");
        ObjectNode n=score(ask.path("ledger"),behavior("价格顾虑","贵"),s,"b","56");score(n.path("ledger"),empty(),s,"c","56");
        ObjectNode newer=behavior("明确购买","新购买");ObjectNode cancelled=score(ask.path("ledger"),behavior("暂缓或取消购买","取消旧决定"),s,"cancel","40");score(cancelled.path("ledger"),newer,s,"fresh","80");
        ObjectNode negative=behavior("价格顾虑","同问题");ObjectNode neg=score(ask.path("ledger"),negative,s,"b","56");ObjectNode severe=behavior("信任拒绝","同问题");((ObjectNode)severe.path("behaviors").get(0)).put("relationship","升级事实").put("related_fact_ref","b:0");score(neg.path("ledger"),severe,s,"c","21");
        // Raw paid_at/order_status cannot manufacture the task's paid event.
        score(init.path("ledger"),behavior("有效支付订单","客户说付款"),high,"b","61");
        s=snapshot();ObjectNode task=s.putArray("verified_task_orders").addObject();task.put("valid",true).put("paid",true).put("order_id","new").put("product_id","p");task.setAll((ObjectNode)s.path("binding"));score(ask.path("ledger"),empty(),s,"b","81");
        // Time deductions need an explicit purchase+receipt+wait chain.
        s=snapshot();ObjectNode wait=s.putArray("waits").addObject();wait.put("id","w").put("type","reply").put("purchase_confirmed",true).put("sent_at","2026-10-10T00:00:00Z");wait.putObject("receipt_proof").put("readback_visible",true);
        ObjectNode timed=score(ask.path("ledger"),empty(),s,"b","51");score(timed.path("ledger"),empty(),s,"c","51");
        wait.put("replied_at","2026-10-14T00:00:00Z");ObjectNode refunded=score(timed.path("ledger"),empty(),s,"d","56");score(refunded.path("ledger"),empty(),s,"e","56");
        wait.remove("replied_at");wait.put("end_at","2026-10-10T10:00:00Z");score(ask.path("ledger"),empty(),s,"b","61");
        wait.remove("end_at");wait.remove("receipt_proof");score(ask.path("ledger"),empty(),s,"b","61");
        System.out.println("RoundScoreCalculatorContractCheck: "+checks+" checks passed");
    }
    private static ObjectNode snapshot(){ObjectNode s=JSON.createObjectNode();s.put("now","2026-10-14T00:00:00Z");s.putObject("binding").put("profile_id","profile").put("customer_id","customer").put("target_hash","target").put("task_id","task");s.putArray("orders");s.putObject("target").put("cycle_product_id","p");return s;}
    private static ObjectNode order(String paid,String received,String quantity){ObjectNode o=JSON.createObjectNode();o.put("paid_at",paid).put("received_at",received).put("order_id",paid);o.putArray("products").addObject().put("product_id","p").put("quantity",quantity);return o;}
    private static ObjectNode empty(){ObjectNode a=JSON.createObjectNode();a.putArray("behaviors");a.putArray("upgrade_signals");a.putArray("downgrade_signals");return a;}
    private static ObjectNode behavior(String name,String key){ObjectNode a=empty();ObjectNode b=a.withArray("behaviors").addObject();b.put("name",name).put("fact_key",key).put("fact",key).put("relationship","新事实").putNull("related_fact_ref");b.putArray("evidence").addObject().put("message_key","message").put("quote",key);int level=switch(name){case "咨询商品知识"->2;case "认可商品价值","成交前正向体验","成交后正向体验"->3;case "主动问价","明确购买","推进购买细节"->4;default->1;};if(level>1){ObjectNode signal=a.withArray("upgrade_signals").addObject();signal.put("level","LV"+level).put("name",name);signal.set("evidence",b.path("evidence").deepCopy());}return a;}
    private static ObjectNode score(JsonNode ledger,JsonNode a,JsonNode s,String request,String expected)throws Exception {ObjectNode r=RoundScoreCalculator.calculate(ledger,a,s,request);assertTrue(r.path("current_round_score").decimalValue().compareTo(new BigDecimal(expected))==0,request+" expected="+expected+" got="+r.path("current_round_score"));return r;}
    private static void assertTrue(boolean ok,String text){checks++;if(!ok)throw new AssertionError(text);}
}
