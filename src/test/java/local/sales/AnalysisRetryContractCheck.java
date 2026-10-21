package local.sales;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
public final class AnalysisRetryContractCheck {
 public static void main(String[] args)throws Exception {
  var json=new ObjectMapper();
  ObjectNode c=(ObjectNode)json.readTree("{\"customer_id\":\"c\",\"conversation_id\":\"v\",\"customer_profile_id\":\"p\",\"account_id\":\"a\",\"enterprise_id\":\"e\",\"control_version\":2,\"business_control_version\":3,\"last_message_seq\":8,\"last_job\":\"r\"}");
  ObjectNode t=(ObjectNode)json.readTree("{\"request_id\":\"r\",\"phase\":\"review\",\"analysis_persistence_status\":\"failed\",\"reply_text\":\"原回复\",\"analysis_payload\":{},\"analysis_snapshot\":{},\"purchase_intent_analysis\":{},\"concern_analysis\":{},\"round_score_result\":{},\"analysis_binding\":{\"customer_id\":\"c\",\"conversation_id\":\"v\",\"profile_id\":\"p\",\"account_id\":\"a\",\"enterprise_id\":\"e\",\"control_version\":2,\"business_control_version\":3,\"through_message_seq\":8}}");
  check(HarnessServer.analysisRetryBlocker(c,t,"r").isEmpty(),"complete original failed result can retry");
  check(!HarnessServer.analysisRetryBlocker(c,t,"old").isEmpty(),"old request refused");
  for(String field:new String[]{"analysis_payload","reply_text","analysis_snapshot","purchase_intent_analysis","concern_analysis","round_score_result"}){
   ObjectNode missing=t.deepCopy();missing.remove(field);check(!HarnessServer.analysisRetryBlocker(c,missing,"r").isEmpty(),"missing "+field+" refused");
  }
  for(String status:new String[]{"pending","saved"}){ObjectNode changed=t.deepCopy();changed.put("analysis_persistence_status",status);check(!HarnessServer.analysisRetryBlocker(c,changed,"r").isEmpty(),status+" refused");}
  ObjectNode newer=c.deepCopy();newer.put("last_message_seq",9);check(!HarnessServer.analysisRetryBlocker(newer,t,"r").isEmpty(),"newer message refused");
  ObjectNode changed=c.deepCopy();changed.put("business_control_version",4);check(!HarnessServer.analysisRetryBlocker(changed,t,"r").isEmpty(),"control change refused");
  t.put("phase","cancelled");check(!HarnessServer.analysisRetryBlocker(c,t,"r").isEmpty(),"cancelled refused");
  System.out.println("AnalysisRetryContractCheck: 13 checks passed");
 }
 static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
}
