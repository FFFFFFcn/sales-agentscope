package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** Stable snapshot binding reads must not request a rewrite of the durable job store. */
public final class BusinessBindingReadContractCheck {
    public static void main(String[] args)throws Exception {
        var json=new ObjectMapper();
        ObjectNode remote=(ObjectNode)json.readTree("{\"customer_profile_id\":\"p1\",\"reception_mode\":\"human\",\"control_version\":2,\"last_message_seq\":9}");
        var identity=json.readTree("{\"enterprise_id\":\"e1\",\"user_id\":\"a1\"}");
        ObjectNode c=json.createObjectNode();ObjectNode jobs=c.putObject("jobs");jobs.putObject("r1").put("text","unchanged history");
        check(HarnessServer.updateBusinessBinding(c,remote,identity),"initial binding must persist");
        check(!HarnessServer.updateBusinessBinding(c,remote,identity),"same read must not persist");
        check(c.path("jobs")==jobs,"history reference must be preserved");
        remote.put("last_message_seq",10);check(HarnessServer.updateBusinessBinding(c,remote,identity),"message watermark change must persist");
        check(!HarnessServer.updateBusinessBinding(c,remote,identity),"repeat watermark must not persist");
        c.put("harness_owned",true).put("reception_mode","ai").put("control_version",8);
        check(HarnessServer.updateBusinessBinding(c,remote,identity),"upstream controls replace cached controls");
        remote.put("control_version",3);check(HarnessServer.updateBusinessBinding(c,remote,identity),"upstream control change persists");
        check(c.path("control_version").asInt()==3&&c.path("reception_mode").asText().equals("human"),"mode and version mirror upstream");
        remote.put("reception_mode","ai");check(HarnessServer.updateBusinessBinding(c,remote,identity),"upstream AUTO is reflected");
        check(c.path("reception_mode").asText().equals("ai"),"upstream AUTO controls automatic reception");
        remote.put("customer_profile_id","p2");check(HarnessServer.updateBusinessBinding(c,remote,identity),"profile change persists");
        System.out.println("BusinessBindingReadContractCheck: 9 checks passed");
    }
    static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
}
