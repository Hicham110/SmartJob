package com.smartjob.mas;

import com.smartjob.mas.agents.ApplicationAgent;
import com.smartjob.mas.agents.CVAdaptationAgent;
import com.smartjob.mas.agents.CVAnalysisAgent;
import com.smartjob.mas.agents.CoverLetterAgent;
import com.smartjob.mas.agents.JobSearchAgent;
import com.smartjob.mas.agents.ManagerAgent;
import com.smartjob.mas.agents.MatchingAgent;
import com.smartjob.mas.agents.StorageAgent;
import com.smartjob.mas.agents.SubmissionAgent;
import com.smartjob.mas.gateway.GatewayServer;
import com.smartjob.mas.util.BackendClient;
import com.smartjob.mas.util.Config;

import jade.core.Profile;
import jade.core.ProfileImpl;
import jade.core.Runtime;
import jade.wrapper.AgentController;
import jade.wrapper.ContainerController;
import jade.wrapper.StaleProxyException;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.logging.Logger;

/**
 * Point d'entrée du système multi-agents SmartJob : démarre le conteneur principal JADE,
 * crée les 9 agents puis la passerelle HTTP.
 *
 * <pre>
 *   java -cp "build/smartjob-mas.jar:lib/*" com.smartjob.mas.SmartJobPlatform [--gui] [--port 1099]
 * </pre>
 * Avec {@code --gui}, l'interface RMA de JADE est lancée (Sniffer, Introspector, DF GUI).
 */
public final class SmartJobPlatform {

    private static final Logger LOG = Logger.getLogger(SmartJobPlatform.class.getName());

    /** Agents créés : nom local → classe. */
    public static final Map<String, Class<?>> AGENTS = new LinkedHashMap<>();

    static {
        AGENTS.put("StorageAgent", StorageAgent.class);
        AGENTS.put("CVAnalysisAgent", CVAnalysisAgent.class);
        AGENTS.put("JobSearchAgent", JobSearchAgent.class);
        AGENTS.put("MatchingAgent", MatchingAgent.class);
        AGENTS.put("CVAdaptationAgent", CVAdaptationAgent.class);
        AGENTS.put("CoverLetterAgent", CoverLetterAgent.class);
        AGENTS.put("SubmissionAgent", SubmissionAgent.class);
        AGENTS.put("ApplicationAgent", ApplicationAgent.class);
        AGENTS.put("ManagerAgent", ManagerAgent.class);
    }

    private final ContainerController container;
    private final GatewayServer gateway;
    private final AgentController manager;

    private SmartJobPlatform(ContainerController container, GatewayServer gateway, AgentController manager) {
        this.container = container;
        this.gateway = gateway;
        this.manager = manager;
    }

    public AgentController manager() {
        return manager;
    }

    public GatewayServer gateway() {
        return gateway;
    }

    /**
     * Démarre la plateforme.
     *
     * @param jadePort    port JADE (IMTP) du conteneur principal
     * @param gatewayPort port HTTP de la passerelle (0 = port libre)
     * @param gui         lance l'interface RMA
     * @param backend     client du backend partagé par les agents (null = configuration .env)
     */
    public static SmartJobPlatform start(int jadePort, int gatewayPort, boolean gui, BackendClient backend)
            throws Exception {
        Runtime rt = Runtime.instance();
        rt.setCloseVM(false);
        Profile profile = new ProfileImpl();
        profile.setParameter(Profile.PLATFORM_ID, "SmartJob");
        profile.setParameter(Profile.MAIN_HOST, "127.0.0.1");
        profile.setParameter(Profile.LOCAL_HOST, "127.0.0.1");
        profile.setParameter(Profile.MAIN_PORT, String.valueOf(jadePort));
        profile.setParameter(Profile.LOCAL_PORT, String.valueOf(jadePort));
        profile.setParameter(Profile.GUI, "false");
        // Pas de MTP HTTP externe : la plateforme n'est joignable que via la passerelle locale
        profile.setParameter(Profile.MTPS, "");
        ContainerController main = rt.createMainContainer(profile);
        if (main == null) {
            throw new IllegalStateException("Impossible de démarrer le conteneur principal JADE (port " + jadePort
                    + " déjà utilisé ?)");
        }
        Object[] args = backend == null ? new Object[0] : new Object[]{backend};
        AgentController managerCtrl = null;
        for (Map.Entry<String, Class<?>> e : AGENTS.entrySet()) {
            AgentController ac = main.createNewAgent(e.getKey(), e.getValue().getName(), args);
            ac.start();
            if (e.getValue() == ManagerAgent.class) {
                managerCtrl = ac;
            }
        }
        if (gui) {
            main.createNewAgent("rma", "jade.tools.rma.rma", new Object[0]).start();
        }
        GatewayServer gw = new GatewayServer(gatewayPort, managerCtrl, ManagerAgent::current, Config.gatewayToken(),
                main.getPlatformName());
        gw.start();
        return new SmartJobPlatform(main, gw, managerCtrl);
    }

    public void shutdown() {
        gateway.stop();
        try {
            container.kill();
        } catch (StaleProxyException e) {
            LOG.fine("Conteneur déjà arrêté");
        }
    }

    public static void main(String[] argv) throws Exception {
        boolean gui = false;
        int port = Config.getInt("JADE_PORT", 1099);
        for (int i = 0; i < argv.length; i++) {
            if ("--gui".equals(argv[i])) {
                gui = true;
            } else if ("--port".equals(argv[i]) && i + 1 < argv.length) {
                port = Integer.parseInt(argv[++i]);
            }
        }
        LOG.info("Backend FastAPI : " + Config.backendUrl());
        SmartJobPlatform platform = start(port, Config.gatewayPort(), gui, null);
        java.lang.Runtime.getRuntime().addShutdownHook(new Thread(platform::shutdown, "smartjob-shutdown"));
        LOG.info("Plateforme SmartJob démarrée : " + AGENTS.size() + " agents, passerelle sur le port "
                + platform.gateway().port());
    }
}
