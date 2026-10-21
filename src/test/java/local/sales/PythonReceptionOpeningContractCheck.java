package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.lang.reflect.Method;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Isolated entry routing and protocol contracts; no production credentials, models, or customer writes. */
public final class PythonReceptionOpeningContractCheck {
    static final String OPENING=PythonReception.OPENING_SOP_ID;
    static final String QUOTE="现在恢复好一些了，之前服用感觉有效果，用过本品";

    static ObjectNode fact(String value,String quote) {
        return obj("status","answered","value",value,"evidence",quote,"source","current");
    }

    static void syncFacts(ObjectNode result) {
        result.withObject("projection").set("sales_facts",result.path("previous_sop_run").path("projection").path("sales_facts").deepCopy());
    }

    static ObjectNode openingResult(ObjectNode binding,boolean negative) {
        ObjectNode result=negative?negativeResult(OPENING,binding):result(binding);
        ObjectNode previous=result.withObject("previous_sop_run");
        previous.put("sop_id",OPENING);
        result.withObject("transition").put("from_sop_id",OPENING);
        String quote=negative?"现在还是疼，之前服用没有改善，用过本品":QUOTE;
        ObjectNode facts=previous.withObject("projection").withObject("sales_facts");
        facts.set("used_before",fact("用过本品",quote));
        facts.set("recovery_status",fact(negative?"现在还是疼":"恢复好一些了",quote));
        facts.set("usage_feedback",fact(negative?"没有改善":"感觉有效果",quote));
        if(negative)facts.set("negative_feedback",fact("没有改善",quote));
        else {
            facts.remove(java.util.List.of("positive_feedback","repurchase_intent"));
            facts.set("positive_feedback",fact("感觉有效果",quote));
        }
        ObjectNode slots=obj();
        for(String field:new String[]{"location","duration","symptoms","diagnosis","medication","used_before"})
            slots.set(field,obj("status","missing"));
        previous.withObject("projection").set("slots",slots);
        result.withObject("projection").set("slots",slots.deepCopy());
        syncFacts(result);return result;
    }

    static void transitionContracts()throws Exception {
        ObjectNode binding=obj("scope","synthetic-opening","conversation_id","c","request_id","r2","through_seq",3);
        ObjectNode refundCommand=PythonReceptionRefundContractCheck.command(OPENING,binding);
        refundCommand.withObject("saved").withObject("binding").set("scope",binding.path("scope"));
        ObjectNode refundResult=PythonReceptionRefundContractCheck.refundResult(OPENING,binding);
        accepts(refundCommand,refundResult);
        ObjectNode refundPrepared=PythonReceptionRefundContractCheck.prepare(refundResult,binding);
        ObjectNode refundPrepare=refundCommand.deepCopy();refundPrepare.put("action","prepare");accepts(refundPrepare,refundPrepared);
        ObjectNode refundReplyPrepared=refundCommand.deepCopy();refundReplyPrepared.put("action","reply_prepared").set("prepared",refundPrepared);accepts(refundReplyPrepared,refundResult);
        accepts(obj("action","delivered","binding",binding,"sop_id",PythonReception.REFUND_SOP_ID,"sop_version","1","saved",refundResult),refundResult);
        for(boolean negative:new boolean[]{false,true}) {
            ObjectNode valid=openingResult(binding,negative);
            ObjectNode command=obj("action","reply","binding",binding,"sop_id",OPENING,"sop_version","1",
                    "context",obj("new_customer_message",negative?"现在还是疼，之前服用没有改善，用过本品":QUOTE,"prior_messages",new JsonNode[0]));
            accepts(command,valid);
            ObjectNode unknown=valid.deepCopy();
            unknown.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("usage_feedback")
                    .put("status","unknown").put("value","不知道").put("evidence","之前服用感觉不知道");
            syncFacts(unknown);
            ObjectNode answeredUnknown=command.deepCopy();answeredUnknown.withObject("context").put("new_customer_message",command.path("context").path("new_customer_message").asText()+"，之前服用感觉不知道");
            accepts(answeredUnknown,unknown);
            unknown.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("usage_feedback")
                    .put("status","declined").put("value","不想说").put("evidence","之前服用感觉不想说");
            syncFacts(unknown);
            answeredUnknown.withObject("context").put("new_customer_message",command.path("context").path("new_customer_message").asText()+"，之前服用感觉不想说");
            accepts(answeredUnknown,unknown);
            for(String field:new String[]{"recovery_status","usage_feedback"}) {
                for(String status:new String[]{"missing","asked","invalid",""}) {
                    ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("status",status);syncFacts(bad);
                    rejects(command,bad,"both opening answers must be resolved: "+field+"/"+status);
                }
                ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject(field).put("evidence","顾问自行判断");syncFacts(bad);
                rejects(command,bad,"opening answer must quote a customer: "+field);
                bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").remove(field);syncFacts(bad);
                rejects(command,bad,"missing opening answer cannot complete: "+field);
            }
            for(String container:new String[]{"run_state","projection"}) {
                ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject(container).put("phase","awaiting");
                rejects(command,bad,"opening must complete: "+container);
            }
            ObjectNode bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").put("outcome","waiting");rejects(command,bad,"waiting opening cannot transition");
            bad=valid.deepCopy();bad.withObject("projection").withObject("slots").withObject("location").put("value","编造部位");rejects(command,bad,"opening preserves original intake slots");
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("projection").withObject("sales_facts").withObject("used_before").put("status","missing");syncFacts(bad);
            rejects(command,bad,"scene or order cannot prove actual use");
            ObjectNode invented=command.deepCopy();invented.withObject("context").put("new_customer_message","你好");rejects(invented,valid,"all transition evidence is customer sourced");
            ObjectNode prepared=valid.deepCopy();prepared.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",binding);
            ObjectNode prepare=command.deepCopy();prepare.put("action","prepare");accepts(prepare,prepared);
            ObjectNode replyPrepared=command.deepCopy();replyPrepared.put("action","reply_prepared").set("prepared",prepared);accepts(replyPrepared,valid);
            bad=valid.deepCopy();bad.withObject("previous_sop_run").withObject("analysis").put("tampered",true);rejects(replyPrepared,bad,"prepared opening archive is immutable");
            ObjectNode delivery=obj("action","delivered","binding",binding,"sop_id",valid.path("sop_id"),"sop_version","1","saved",valid);accepts(delivery,valid);
            bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));rejects(delivery,bad,"delivery preserves opening archive");
            ObjectNode forbidden=openingResult(binding,false);forbidden.put("sop_id",FIRST_USE).withObject("transition").put("to_sop_id",FIRST_USE);
            rejects(command,forbidden,"opening may only enter existing repurchase or negative flow");
        }
    }

    static void scenarioContracts(Path temp)throws Exception {
        AtomicReference<String> remoteScene=new AtomicReference<>("");AtomicInteger writes=new AtomicInteger();
        HttpServer upstream=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        upstream.createContext("/",exchange->{
            JsonNode data;int status=200;
            if(!exchange.getRequestMethod().equals("GET")){writes.incrementAndGet();status=405;data=obj();}
            else data=switch(exchange.getRequestURI().getPath()) {
                case "/employee/me" -> obj("user_id","a","enterprise_id","e");
                case "/customer/1" -> {
                    ObjectNode customer=obj("customer_id","1","enterprise_id","e","conversation_id","c","current_profile_id","p");
                    if(!remoteScene.get().isEmpty())customer.put("initial_scene",remoteScene.get());yield customer;
                }
                case "/conversation/c" -> obj("conversation_id","c","customer_id","1","reception_mode","AUTO","control_version",1,"last_message_seq",0);
                default -> {status=404;yield obj();}
            };
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);exchange.close();
        });
        upstream.start();
        try {
            String base="http://127.0.0.1:"+upstream.getAddress().getPort();Path auth=temp.resolve("fixture-auth.json"),receipts=temp.resolve("entry-receipts.json");
            Files.writeString(auth,obj("base_url",base).toString());
            ObjectNode receipt=obj("body",obj("scenario","outside_cycle"),"payload",obj("initial_scene","OUT_OF_CYCLE"),"receipt",obj("customer_id","1","conversation_id","c"));
            Files.writeString(receipts,obj(base+"|e|create|r",receipt).toString());
            BusinessGateway gateway=new BusinessGateway(auth,"fixture",receipts);
            check(gateway.businessConversation("1").path("entry_scenario").asText().equals("outside_cycle"),"exact creation receipt restores scenario when old customer response omits it");
            for(String[] scene:new String[][]{{"FIRST_CONSULTATION","new"},{"HISTORICAL_REPURCHASE","repurchase"},{"OUT_OF_CYCLE","outside_cycle"}}) {
                remoteScene.set(scene[0]);
                ObjectNode conversation=(ObjectNode)gateway.businessConversation("1");
                check(conversation.path("entry_scenario").asText().equals(scene[1]),"authenticated customer scene has precedence");
                ObjectNode customer=obj();HarnessServer.updateBusinessBinding(customer,conversation,obj("enterprise_id","e","user_id","a"));
                check(customer.path("entry_scenario").asText().equals(scene[1]),"Harness retains exact entry scenario");
                check(HarnessServer.initialSopId(customer).equals(scene[1].equals("new")?PythonReception.SOP_ID:OPENING),"only returning scenes select opening");
                ObjectNode partial=conversation.deepCopy();partial.remove("entry_scenario");HarnessServer.updateBusinessBinding(customer,partial,obj("enterprise_id","e","user_id","a"));
                check(customer.path("entry_scenario").asText().equals(scene[1]),"partial reception update retains known entry scene");
            }
            remoteScene.set("");
            for(String mismatch:new String[]{"enterprise","customer","conversation"}) {
                ObjectNode invalid=receipt.deepCopy();String enterprise="e";
                if(mismatch.equals("enterprise"))enterprise="other";else invalid.withObject("receipt").put(mismatch.equals("customer")?"customer_id":"conversation_id","other");
                Path wrong=temp.resolve("wrong-"+mismatch+".json");Files.writeString(wrong,obj(base+"|"+enterprise+"|create|r",invalid).toString());
                BusinessGateway isolated=new BusinessGateway(auth,"fixture",wrong);
                check(isolated.businessConversation("1").path("entry_scenario").asText().isEmpty(),"receipt cannot cross "+mismatch+" binding");
            }
            check(writes.get()==0,"scenario lookup performs no upstream writes");
        } finally {upstream.stop(0);}
    }

    static ObjectNode source(String text){return obj("prior_messages",new JsonNode[0],"new_customer_message",text);}

    static void harnessContracts(Path temp)throws Exception {
        AtomicReference<ObjectNode> last=new AtomicReference<>();
        PythonReception.Runner runner=command->{
            last.set(command.deepCopy());String action=command.path("action").asText();ObjectNode result;
            if(action.equals("reply_prepared"))result=(ObjectNode)command.path("prepared").deepCopy();
            else if(action.equals("delivered"))result=(ObjectNode)command.path("saved").deepCopy();
            else result=envelope(command.path("sop_id").asText(),command.path("saved").path("sop_run_id").asText("fixture-run"),(ObjectNode)command.path("binding"));
            result.set("binding",command.path("binding").deepCopy());result.put("reply_text","请问您现在恢复得怎么样？");
            if(action.equals("prepare"))result.putNull("reply_text").put("prepared_version",PythonReception.PREPARATION_VERSION).set("prepared_binding",command.path("binding").deepCopy());
            return result;
        };
        Path auth=temp.resolve("unused-auth.json");Files.writeString(auth,obj("base_url","http://127.0.0.1:1").toString());
        HarnessServer app=new HarnessServer(new BusinessGateway(auth,"fixture",temp.resolve("unused-receipts.json")),temp.resolve("harness/store.json"),
                (owner,conversation,request,prompt)->"unused",null,null,null,null,null,runner);
        try {
            var stateField=HarnessServer.class.getDeclaredField("state");stateField.setAccessible(true);ObjectNode state=(ObjectNode)stateField.get(app);
            Method prepare=HarnessServer.class.getDeclaredMethod("prepareReception",String.class,String.class,String.class,String.class,String.class);prepare.setAccessible(true);
            Method reply=HarnessServer.class.getDeclaredMethod("receptionReply",String.class,String.class,String.class,String.class,String.class,ObjectNode.class,ObjectNode.class);reply.setAccessible(true);
            Method confirm=HarnessServer.class.getDeclaredMethod("confirmReceptionDelivery",ObjectNode.class,ObjectNode.class);confirm.setAccessible(true);
            Method welcome=HarnessServer.class.getDeclaredMethod("confirmWelcomeSop",ObjectNode.class,ObjectNode.class);welcome.setAccessible(true);
            for(String scene:new String[]{"new","repurchase","outside_cycle"}) {
                String expected=scene.equals("new")?PythonReception.SOP_ID:OPENING;
                ObjectNode c=obj("customer_id","fixture-"+scene,"conversation_id","c","entry_scenario",scene,"control_version",1,"messages",new JsonNode[0],"jobs",obj());
                state.withObject("customers").set(c.path("customer_id").asText(),c);
                ObjectNode welcomeRecord=obj("body",obj("client_message_id","welcome"),"receipt",obj("conversation_id","c","message_id","welcome-message","seq",1));
                welcome.invoke(app,c,welcomeRecord);check(last.get().path("sop_id").asText().equals(expected),"welcome chooses scene entry");
                check(last.get().path("entry_scenario").asText().equals(scene),"welcome passes explicit entry scenario");
                c.remove("reception_runs");
                ObjectNode task=obj("request_id","r","phase","processing","control_version",1,"through_seq",2);c.withObject("jobs").set("r",task);
                ObjectNode prepared=(ObjectNode)prepare.invoke(app,c.path("customer_id").asText(),"c","r","你好",source("你好").toString());
                check(last.get().path("sop_id").asText().equals(expected),"prepare chooses scene entry");
                ObjectNode result=(ObjectNode)reply.invoke(app,c.path("customer_id").asText(),"c","r","你好",source("你好").toString(),obj(),prepared);
                check(last.get().path("action").asText().equals("reply_prepared")&&last.get().path("sop_id").asText().equals(expected),"prepared reply retains original SOP");
                task.put("message_id","visible-message");confirm.invoke(app,c,task);
                check(last.get().path("action").asText().equals("delivered")&&last.get().path("sop_id").asText().equals(expected),"delivered restores original SOP");
                c.withObject("reception_runs").set("c",envelope(PythonReception.SOP_ID,"existing-first-run",obj("scope","local","conversation_id","c","request_id","prior","through_seq",1)));
                ObjectNode restoredTask=obj("request_id","restored","phase","processing","control_version",1,"through_seq",3);c.withObject("jobs").set("restored",restoredTask);
                prepare.invoke(app,c.path("customer_id").asText(),"c","restored","你好",source("你好").toString());
                check(last.get().path("sop_id").asText().equals(PythonReception.SOP_ID)&&last.get().path("saved").path("sop_run_id").asText().equals("existing-first-run"),"prepare preserves saved first consultation");
                ObjectNode legacyTask=obj("request_id","legacy","phase","processing","control_version",1,"through_seq",3);c.withObject("jobs").set("legacy",legacyTask);
                reply.invoke(app,c.path("customer_id").asText(),"c","legacy","你好",source("你好").toString(),obj(),null);
                check(last.get().path("sop_id").asText().equals(PythonReception.SOP_ID)&&last.get().path("saved").path("sop_run_id").asText().equals("existing-first-run"),"saved run remains authoritative after scenario routing");
                c.remove("reception_runs");ObjectNode initialLegacy=obj("request_id","initial-legacy","phase","processing","control_version",1,"through_seq",4);c.withObject("jobs").set("initial-legacy",initialLegacy);
                reply.invoke(app,c.path("customer_id").asText(),"c","initial-legacy","你好",source("你好").toString(),obj(),null);
                check(last.get().path("sop_id").asText().equals(expected),"legacy first reply chooses scene entry");
                check(result.path("sop_id").asText().equals(expected),"result keeps selected SOP");
            }
        } finally {app.shutdown();}
    }

    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("repurchase-opening-contract-");
        scenarioContracts(temp);transitionContracts();harnessContracts(temp);
        if(args.length>0)for(JsonNode row:JSON.readTree(Files.readString(Path.of(args[0]))))
            accepts((ObjectNode)row.path("command"),(ObjectNode)row.path("result"));
        System.out.println("PythonReceptionOpeningContractCheck passed: authenticated and durable scenario routing, new/returning entries, immutable saved runs, prepare/prepared/delivered identity, both opening answers and customer evidence, completed-source repurchase/negative branches; no model or production calls.");
    }
}
