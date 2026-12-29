package com.smartjob.mas.util;

/** Erreur métier remontée par un agent ; transmise au demandeur dans un message ACL FAILURE. */
public class AgentException extends Exception {

    private static final long serialVersionUID = 1L;
    private final String code;

    public AgentException(String code, String message) {
        super(message);
        this.code = code;
    }

    public String getCode() {
        return code;
    }
}
