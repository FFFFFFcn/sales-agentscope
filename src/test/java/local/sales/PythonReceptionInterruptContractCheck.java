package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.concurrent.*;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** Request-bound cancellation must reach runners without poisoning executor threads. */
public final class PythonReceptionInterruptContractCheck {
    static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception {
        ObjectNode normalized=PythonReception.context("{\"prior_messages\":[{\"role\":\"customer\",\"seq\":1,\"text\":\"膝盖疼\"}],\"interrupted_customer_messages\":[{\"seq\":1,\"content\":\"膝盖疼\"}]}","三个月了",obj());
        check(normalized.path("prior_messages").path(0).path("seq").asInt()==1,"normalized history preserves original identity");
        check(normalized.path("interrupted_customer_messages").size()==1,"unanswered whitelist forwarded");
        Process replay=new ProcessBuilder(".tools/sop-venv/bin/python","-c","""
                import json,sys
                sys.path.insert(0,'scripts')
                from reception_agent import validate_analysis
                from intake_sop import REGISTRY
                context=json.load(sys.stdin)
                raw=dict(updates=[dict(field='location',status='answered',value='膝盖',evidence='膝盖疼',source='prior:0')],control='continue',control_evidence=None,optional_question=None)
                result=validate_analysis(raw,context,dict(projection={}),REGISTRY[('first_consultation','1')])
                assert result['updates'][0]['value']=='膝盖'
                """).redirectError(ProcessBuilder.Redirect.INHERIT).start();
        try(var stdin=replay.getOutputStream()){stdin.write(normalized.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));}
        check(replay.waitFor(10,TimeUnit.SECONDS) && replay.exitValue()==0,"Java context to Python saved-SOP evidence integration");
        CountDownLatch started=new CountDownLatch(1);
        PythonReception reception=new PythonReception(command->{started.countDown();Thread.sleep(60_000);return obj();});
        ObjectNode command=obj("action","inspect","binding",obj("scope","isolated","conversation_id","conversation","request_id","old"));
        ExecutorService pool=Executors.newSingleThreadExecutor();
        try {
            Future<String> first=pool.submit(()->{try{reception.run(command);return "unexpected";}catch(IOException expected){return expected.getMessage();}});
            check(started.await(2,TimeUnit.SECONDS),"runner started");
            check(!reception.interrupt("other","conversation","old"),"foreign scope isolated");
            check(!first.isDone(),"foreign cancellation does not stop this runner");
            check(reception.interrupt("isolated","conversation","old"),"bound runner found");
            check(first.get(2,TimeUnit.SECONDS).equals("python_reception_interrupted"),"interruption is not a reply");
            check(!pool.submit(()->Thread.currentThread().isInterrupted()).get(),"pooled thread clean");
            try {reception.run(command);throw new AssertionError("cancelled request replayed");}
            catch(IOException expected){check(expected.getMessage().equals("python_reception_interrupted"),"cancelled tombstone");}
            PythonReception gap=new PythonReception(c->{throw new AssertionError("cancelled before registration");});
            gap.interrupt("isolated","conversation","old");
            try {gap.run(command);throw new AssertionError("gap cancellation lost");}
            catch(IOException expected){check(expected.getMessage().equals("python_reception_interrupted"),"pre-registration cancellation");}
            System.out.println("Python reception cancellation checks passed: scope, runner, pool cleanup, replay and registration gap.");
        } finally {pool.shutdownNow();}
    }
}
