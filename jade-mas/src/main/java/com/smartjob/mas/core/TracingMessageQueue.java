package com.smartjob.mas.core;

import jade.core.MessageQueue;
import jade.lang.acl.ACLMessage;
import jade.lang.acl.MessageTemplate;
import jade.util.leap.List;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedList;

/**
 * File de messages d'agent (extension prévue par JADE via {@code Agent.createMessageQueue()}).
 * Comportement identique à la file interne de JADE (FIFO, taille maximale) ; en plus,
 * chaque message de l'ontologie SmartJob livré à l'agent est consigné dans
 * {@link MessageTrace}. Les accès sont synchronisés par JADE sur l'instance de la file.
 */
public class TracingMessageQueue implements MessageQueue {

    private final LinkedList<ACLMessage> list = new LinkedList<>();
    private int maxSize;

    @Override
    public void addFirst(ACLMessage msg) {
        if (maxSize != 0 && list.size() >= maxSize) {
            list.removeFirst();
        }
        list.addFirst(msg);
    }

    @Override
    public void addLast(ACLMessage msg) {
        if (maxSize != 0 && list.size() >= maxSize) {
            list.removeFirst();
        }
        if (SmartJobOntology.ONTOLOGY.equals(msg.getOntology())) {
            MessageTrace.record(msg);
        }
        list.addLast(msg);
    }

    @Override
    public int getMaxSize() {
        return maxSize;
    }

    @Override
    public void setMaxSize(int newSize) {
        if (newSize < 0) {
            throw new IllegalArgumentException("Taille de file invalide");
        }
        maxSize = newSize;
    }

    @Override
    public boolean isEmpty() {
        return list.isEmpty();
    }

    @Override
    public ACLMessage receive(MessageTemplate pattern) {
        Iterator<ACLMessage> it = list.iterator();
        while (it.hasNext()) {
            ACLMessage m = it.next();
            if (pattern == null || pattern.match(m)) {
                it.remove();
                return m;
            }
        }
        return null;
    }

    @Override
    public java.util.List<ACLMessage> receive(MessageTemplate pattern, int max) {
        java.util.List<ACLMessage> out = new ArrayList<>();
        Iterator<ACLMessage> it = list.iterator();
        while (it.hasNext() && (max < 0 || out.size() < max)) {
            ACLMessage m = it.next();
            if (pattern == null || pattern.match(m)) {
                it.remove();
                out.add(m);
            }
        }
        return out.isEmpty() ? null : out;
    }

    @Override
    @SuppressWarnings("unchecked")
    public void copyTo(List target) {
        for (ACLMessage m : list) {
            target.add(m);
        }
    }

    @Override
    public int size() {
        return list.size();
    }
}
