package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.math.BigDecimal;

/** Synthetic current-message evidence and deterministic scoring; no model or business API. */
public final class RoundScoreOrderReportContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final String REPORT=RoundScoreContext.ORDER_REPORT;
    private static int checks;
    private static void check(boolean ok,String name){checks++;if(!ok)throw new AssertionError(name);}
    private static ObjectNode input(JsonNode ledger,String text){
        ObjectNode input=JSON.createObjectNode();
        input.putObject("binding").put("scope","synthetic").put("customer_id","customer").put("profile_id","profile")
                .put("target_id","target").put("target_hash","target-hash").put("conversation_id","conversation").put("task_id","task");
        ObjectNode current=input.putObject("current_message").put("message_key","current").put("role","customer").put("text",text);
        input.putArray("messages").add(current.deepCopy());input.putArray("orders");input.putArray("waits");
        input.putObject("target").put("cycle_product_id","product");input.put("now","2026-10-19T00:00:00Z");
        input.put("rule_version",RoundScoreContext.RULE_VERSION);input.set("previous_ledger",ledger==null?JSON.createObjectNode():ledger.deepCopy());
        return input;
    }
    private static ObjectNode raw(String name,String text,String relation,String ref){
        ObjectNode raw=JSON.createObjectNode(),b=raw.putArray("behaviors").addObject();
        b.put("name",name).put("fact",text).put("relationship",relation);
        if(ref==null)b.putNull("related_fact_ref");else b.put("related_fact_ref",ref);
        if(relation.equals("新事实"))b.put("fact_key",name.equals(REPORT)?"当前目标商品的本次订单成交":"当前目标商品的本次"+name);
        b.putArray("evidence").addObject().put("message_key","current").put("quote",text);raw.putArray("state_signals");
        return raw;
    }
    private static ObjectNode empty(){ObjectNode n=JSON.createObjectNode();n.putArray("behaviors");n.putArray("state_signals");return n;}
    private static ObjectNode run(JsonNode ledger,ObjectNode raw,ObjectNode input,String id,String expected)throws Exception{
        ObjectNode analysis=RoundScoreContext.validate(raw.toString(),input);
        ObjectNode result=RoundScoreCalculator.calculate(ledger,analysis,input,id);
        check(result.path("current_round_score").decimalValue().compareTo(new BigDecimal(expected))==0,id+": expected "+expected+" got "+result);
        check(result.path("current_stage").asText().equals(new BigDecimal(expected).compareTo(new BigDecimal("81"))>=0?"LV5":new BigDecimal(expected).compareTo(new BigDecimal("61"))>=0?"LV4":new BigDecimal(expected).compareTo(new BigDecimal("41"))>=0?"LV3":new BigDecimal(expected).compareTo(new BigDecimal("21"))>=0?"LV2":"LV1"),id+" stage");
        return result;
    }
    private static void rejects(ObjectNode raw,ObjectNode input,String error)throws Exception{
        try{RoundScoreContext.validate(raw.toString(),input);}catch(IOException expected){check(expected.getMessage().equals("invalid_round_score_"+error),error+": "+expected);return;}
        throw new AssertionError("invalid source accepted: "+error);
    }
    private static ObjectNode verified(ObjectNode input,String id){
        ObjectNode order=input.withArray("verified_task_orders").addObject();order.setAll((ObjectNode)input.path("binding"));
        return order.put("valid",true).put("paid",true).put("order_id",id).put("product_id","product");
    }
    public static void main(String[] args)throws Exception{
        ObjectNode first=input(null,"我已经下单了"),reported=run(null,raw(REPORT,"我已经下单了","新事实",null),first,"reported","81");
        check(reported.path("score_changes").get(0).path("points").asInt()==20,"report awards 20 with LV5 floor");
        check(reported.path("ledger").path("facts").get(0).path("name").asText().equals(REPORT),"self-report provenance retained");
        check(!reported.path("ledger").path("facts").get(0).has("order_evidence")&&first.path("orders").isEmpty(),"message never manufactures a business order");
        JsonNode ledger=reported.path("ledger");
        ObjectNode repeat=run(ledger,raw(REPORT,"已经付款了","重复事实","reported:0"),input(ledger,"已经付款了"),"repeat","81");
        check(repeat.path("score_changes").isEmpty(),"same completion never awards twice");
        ObjectNode extra=raw(REPORT,"我下单了","新事实",null);((ObjectNode)extra.path("behaviors").get(0)).put("fact_key","当前目标商品的另一种下单表述");
        ObjectNode renamedRepeat=run(ledger,extra,input(ledger,"我下单了"),"renamed-repeat","81");
        check(renamedRepeat.path("ledger").path("facts").size()==1,"different wording cannot create a second completion root");
        run(renamedRepeat.path("ledger"),raw(REPORT,"刚才说错了，其实还没下单","纠正事实","reported:0"),input(renamedRepeat.path("ledger"),"刚才说错了，其实还没下单"),"retract-after-renamed-repeat","0");
        run(ledger,raw(REPORT,"订单号说错了，已下单的订单是123","重复事实","reported:0"),input(ledger,"订单号说错了，已下单的订单是123"),"detail-correction","81");
        ObjectNode corrected=run(ledger,raw(REPORT,"刚才说错了，其实还没下单","纠正事实","reported:0"),input(ledger,"刚才说错了，其实还没下单"),"retracted","0");
        check(!corrected.path("ledger").path("facts").get(0).path("active").asBoolean(),"retracted report inactive");
        ObjectNode bought=run(null,raw("明确购买","我要买两瓶","新事实",null),input(null,"我要买两瓶"),"intent","61");
        ObjectNode fromIntent=run(bought.path("ledger"),raw(REPORT,"已下单，还没付款","新事实",null),input(bought.path("ledger"),"已下单，还没付款"),"after-intent","81");
        check(fromIntent.path("ledger").path("facts").size()==2,"completion remains independent of purchase intention");
        ObjectNode highInput=input(null,"我要买两瓶");
        highInput.withArray("orders").addObject().put("paid_at","2026-10-18T00:00:00Z").put("received_at","2026-10-18T00:00:00Z").putArray("products").addObject().put("product_id","product").put("quantity",10);
        ObjectNode eighty=run(null,raw("明确购买","我要买两瓶","新事实",null),highInput,"score80","80");
        run(eighty.path("ledger"),raw(REPORT,"已经付款","新事实",null),input(eighty.path("ledger"),"已经付款"),"from80","100");
        ObjectNode afterReport=input(ledger,"收到支付核实");verified(afterReport,"order1");
        ObjectNode confirmed=run(ledger,empty(),afterReport,"verified-after-report","81");
        check(confirmed.path("ledger").path("facts").size()==2,"both evidence sources retained");
        run(confirmed.path("ledger"),raw(REPORT,"刚才说错了，其实还没下单","纠正事实","reported:0"),input(confirmed.path("ledger"),"刚才说错了，其实还没下单"),"retract-with-real-order","81");
        ObjectNode realInput=input(null,"核实支付");verified(realInput,"order1");
        ObjectNode real=run(null,empty(),realInput,"verified-first","81");
        run(real.path("ledger"),raw(REPORT,"我已下单","新事实",null),input(real.path("ledger"),"我已下单"),"report-after-verified","81");
        ObjectNode simultaneous=input(null,"我已下单");verified(simultaneous,"order1");run(null,raw(REPORT,"我已下单","新事实",null),simultaneous,"same-round","81");
        ObjectNode secondReal=input(confirmed.path("ledger"),"第二笔独立订单");verified(secondReal,"order2");run(confirmed.path("ledger"),empty(),secondReal,"second-real-order","100");
        ObjectNode legacyInput=input(null,"我要买两瓶");legacyInput.put("rule_version",RoundScoreContext.LEGACY_RULE_VERSION);
        ObjectNode legacy=run(null,raw("明确购买","我要买两瓶","新事实",null),legacyInput,"legacy","61");
        JsonNode originalRounds=legacy.path("ledger").path("rounds").deepCopy();
        ObjectNode migrated=run(legacy.path("ledger"),raw(REPORT,"我已下单","新事实",null),input(legacy.path("ledger"),"我已下单"),"new-rule","81");
        check(migrated.path("ledger").path("rule_version").asText().equals(RoundScoreContext.RULE_VERSION),"old ledger continues under current rule");
        check(migrated.path("ledger").path("rounds").get(0).equals(originalRounds.get(0)),"original round/receipt unchanged");
        ObjectNode originalAnalysis=RoundScoreContext.validate(raw("明确购买","我要买两瓶","新事实",null).toString(),legacyInput);
        ObjectNode oldReceipt=RoundScoreCalculator.calculate(migrated.path("ledger"),originalAnalysis,legacyInput,"legacy");
        check(oldReceipt.path("current_round_score").asInt()==61,"original v1 request remains idempotent after migration");
        try{RoundScoreCalculator.calculate(migrated.path("ledger"),originalAnalysis,legacyInput,"new-v1-request");throw new AssertionError("rule downgrade accepted");}
        catch(IOException expected){check(expected.getMessage().equals("score_rule_version_conflict"),"new requests cannot downgrade the ledger rule");}
        ObjectNode canonical=RoundScoreContext.validate(raw(REPORT,"我已下单","新事实",null).toString(),input(null,"我已下单"));
        check(canonical.path("upgrade_signals").get(0).path("level").asText().equals("LV5"),"backend copies report evidence to LV5 signal");
        ObjectNode noGate=canonical.deepCopy();noGate.withArray("upgrade_signals").removeAll();rejects(noGate,input(null,"我已下单"),"order_report_upgrade_missing");
        try{RoundScoreCalculator.calculate(null,noGate,input(null,"我已下单"),"report-without-gate");throw new AssertionError("report without upgrade accepted by calculator");}
        catch(IOException expected){check(expected.getMessage().equals("score_order_report_upgrade_missing"),"calculator rejects report without LV5 signal");}
        ObjectNode bad=raw(REPORT,"我已下单","新事实",null);((ObjectNode)bad.path("behaviors").get(0).path("evidence").get(0)).put("message_key","historical");rejects(bad,input(null,"我已下单"),"evidence_source");
        bad=raw(REPORT,"我已下单","新事实",null);rejects(bad,input(null,"我还没下单"),"evidence_source");
        ObjectNode assistant=input(null,"我已下单");assistant.withObject("current_message").put("role","assistant");rejects(bad,assistant,"current_role");
        bad=raw("有效支付订单","我已下单","新事实",null);rejects(bad,input(null,"我已下单"),"enum");
        bad=raw(REPORT,"其实没下单","纠正事实","verified-first:0");rejects(bad,input(real.path("ledger"),"其实没下单"),"order_report_fact_ref");
        ObjectNode refusal=run(null,raw("拒绝营销","不要再推销","新事实",null),input(null,"不要再推销"),"refusal","0");
        run(refusal.path("ledger"),raw(REPORT,"我已下单","新事实",null),input(refusal.path("ledger"),"我已下单"),"still-refused","20");
        System.out.println("RoundScoreOrderReportContractCheck: "+checks+" checks passed; isolated fixtures only.");
    }
}
