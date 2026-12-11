# Sandbox for LegacyLift: compiles and runs the original COBOL and the generated Java.
FROM eclipse-temurin:21-jdk

RUN apt-get update \
 && apt-get install -y --no-install-recommends gnucobol3 maven \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /work
