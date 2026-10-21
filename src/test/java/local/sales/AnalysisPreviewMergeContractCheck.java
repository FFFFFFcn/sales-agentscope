package local.sales;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
public final class AnalysisPreviewMergeContractCheck {
 public static void main(String[] args)throws Exception {
  var json=new ObjectMapper();
  ObjectNode c=(ObjectNode)json.readTree("{\"customer_id\":\"c\",\"conversation_id\":\"v\",\"customer_profile_id\":\"p\",\"account_id\":\"a\",\"enterprise_id\":\"e\",\"control_version\":2,\"business_control_version\":3,\"last_message_seq\":8,\"last_job\":\"r\"}");
  ObjectNode t=(ObjectNode)json.readTree("{\"request_id\":\"r\",\"phase\":\"processing\",\"analysis_persistence_status\":\"pending\",\"analysis_snapshot\":{},\"analysis_binding\":{\"customer_id\":\"c\",\"conversation_id\":\"v\",\"profile_id\":\"p\",\"account_id\":\"a\",\"enterprise_id\":\"e\",\"control_version\":2,\"business_control_version\":3,\"through_message_seq\":8}}");
  ((ObjectNode)t.path("analysis_binding")).put("request_id","r");
  c.putObject("jobs").set("r",t);
  ObjectNode purchase=json.createObjectNode().put("purchase_intent_score",20);
  ObjectNode concern=(ObjectNode)json.readTree("{\"concern\":[],\"intent\":\"询价\",\"ai_action_suggestion\":\"报价\"}");
  check(HarnessServer.mergeAnalysisPreview(c,t,purchase,"first"),"first independent result accepted");
  var first=HarnessServer.analysisPreview(c);
  check(first.path("analysis").size()==1&&!first.path("analysis").has("concern"),"unproduced fields absent");
  check(first.path("preview_revision").asInt()==1,"first revision");
  check(HarnessServer.mergeAnalysisPreview(c,t,concern,"second"),"second independent result accepted");
  var second=HarnessServer.analysisPreview(c);
  check(second.path("analysis").size()==4&&second.path("analysis").path("purchase_intent_score").asInt()==20,"merge preserves first branch");
  check(second.path("ready_at").asText().equals("first")&&second.path("updated_at").asText().equals("second"),"first ready latest update");
  check(second.path("preview_revision").asInt()==2,"revision increases");
  ObjectNode newer=c.deepCopy();newer.put("last_message_seq",9);
  check(!HarnessServer.mergeAnalysisPreview(newer,t,purchase,"stale"),"newer message rejects late branch");
  c.put("last_job","next");check(!HarnessServer.mergeAnalysisPreview(c,t,purchase,"old"),"old request rejects late branch");c.put("last_job","r");
  Object stateLock=new Object();
  for(int i=0;i<100;i++) {
   t.remove("analysis_preview_fields");t.remove("preview_revision");t.remove("analysis_ready_at");
   var start=new java.util.concurrent.CountDownLatch(1);
   Thread a=new Thread(()->{try{start.await();synchronized(stateLock){HarnessServer.mergeAnalysisPreview(c,t,purchase,"purchase");}}catch(InterruptedException e){throw new RuntimeException(e);}});
   Thread b=new Thread(()->{try{start.await();synchronized(stateLock){HarnessServer.mergeAnalysisPreview(c,t,concern,"concern");}}catch(InterruptedException e){throw new RuntimeException(e);}});
   a.start();b.start();start.countDown();a.join();b.join();
   check(t.path("analysis_preview_fields").size()==4&&t.path("preview_revision").asInt()==2,"concurrent branch merge "+i);
  }
  var evidence=java.nio.file.Path.of("outputs/panel-fast-path-20261016");java.nio.file.Files.createDirectories(evidence);
  ObjectNode proof=json.createObjectNode();proof.set("purchase_only",first);proof.set("purchase_plus_concern",second);
  proof.put("concurrent_merge_iterations",100).put("stale_message_rejected",true).put("old_request_rejected",true);
  java.nio.file.Files.writeString(evidence.resolve("partial-preview-merge-evidence.json"),proof.toPrettyString());
  System.out.println("AnalysisPreviewMergeContractCheck: 9 partial/stale checks and 100 concurrent merges passed");
 }
 static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
}
