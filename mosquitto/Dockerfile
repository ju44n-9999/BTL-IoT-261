FROM eclipse-mosquitto:2
COPY config/mosquitto.conf /mosquitto/config/mosquitto.conf
COPY config/acl /mosquitto/config/acl
COPY config/entrypoint.sh /entrypoint.sh
USER root
RUN sed -i 's/\r$//' /entrypoint.sh && chmod 755 /entrypoint.sh
ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
