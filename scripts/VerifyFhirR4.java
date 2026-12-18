import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import org.hl7.fhir.r4.formats.JsonParser;
import org.hl7.fhir.r4.model.*;

/** Loopback exchange consumer using the HL7 Java R4 reference model and parser. */
class VerifyFhirR4 {
    private static final class VerificationFailure extends RuntimeException {
        VerificationFailure(String detail) {
            super(detail);
        }
    }

    private final HttpClient http = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5)).build();
    private final JsonParser parser = new JsonParser();
    private final URI base;
    private final Path fixtures;

    VerifyFhirR4(URI base, Path fixtures) {
        require("http".equals(base.getScheme()) && "127.0.0.1".equals(base.getHost())
                && base.getPort() > 0 && "/fhir/R4/".equals(base.getPath()),
                "Disposable loopback FHIR URL required");
        this.base = base;
        this.fixtures = fixtures;
    }

    private static void require(boolean actual, String check) {
        if (!actual) throw new VerificationFailure(check);
    }

    Resource request(String path, String token, Resource body, String condition, int expected, String fixture)
            throws Exception {
        URI target = base.resolve(path);
        require(base.getScheme().equals(target.getScheme()) && base.getAuthority().equals(target.getAuthority())
                && target.getPath().startsWith(base.getPath()), "Continuation left the trusted loopback API");
        HttpRequest.Builder request = HttpRequest.newBuilder(target)
                .timeout(Duration.ofSeconds(10)).header("Accept", "application/fhir+json");
        if (!token.isEmpty()) request.header("Authorization", "Bearer " + token);
        if (body != null) {
            request.header("Content-Type", "application/fhir+json")
                    .POST(HttpRequest.BodyPublishers.ofString(parser.composeString(body)));
        }
        if (condition != null) request.header("If-None-Exist", condition);
        HttpResponse<byte[]> response = http.send(request.build(), HttpResponse.BodyHandlers.ofByteArray());
        require(response.statusCode() == expected, "Unexpected HTTP status for " + fixture + ": " + response.statusCode());
        require(response.headers().firstValue("Content-Type").orElse("").startsWith("application/fhir+json"),
                "FHIR JSON media type required");
        require(response.headers().firstValue("Cache-Control").orElse("").contains("no-store"), "Missing no-store");
        Resource resource = parser.parse(response.body());
        if (expected >= 400) require(resource instanceof OperationOutcome, "Expected OperationOutcome");
        if (expected == 201) {
            String location = response.headers().firstValue("Location").orElse("");
            require(location.equals(base.resolve(resource.fhirType() + "/" + resource.getId()).toString()),
                    "Creation Location must identify the returned resource");
        }
        Files.write(fixtures.resolve(fixture + ".json"), response.body());
        return resource;
    }

    private static String identifierQuery(String value) {
        return "identifier=" + URLEncoder.encode("urn:one|" + value, StandardCharsets.UTF_8);
    }

    void verify(String token, String peer, String existingPatient, String report) throws Exception {
        CapabilityStatement capability = (CapabilityStatement) request("metadata", token, null, null, 200, "capability");
        require(capability.getFhirVersion() == Enumerations.FHIRVersion._4_0_1, "FHIR version mismatch");
        Set<String> resources = new HashSet<>();
        for (var entry : capability.getRestFirstRep().getResource()) {
            resources.add(entry.getType());
            boolean writable = !entry.getType().equals("DiagnosticReport");
            Set<String> interactions = new HashSet<>();
            for (var interaction : entry.getInteraction()) interactions.add(interaction.getCode().toCode());
            require(interactions.equals(writable ? Set.of("read", "search-type", "create") : Set.of("read", "search-type")),
                    "Unexpected advertised interaction");
            Set<String> parameters = new HashSet<>();
            for (var parameter : entry.getSearchParam()) parameters.add(parameter.getName());
            require(parameters.equals(Set.of(writable ? "identifier" : "patient", "_count"))
                    && entry.getConditionalCreate() == writable, "Search or conditional-create advertisement differs");
        }
        require(resources.equals(Set.of("Patient", "ServiceRequest", "DiagnosticReport")), "Resource advertisement mismatch");
        require(request("OperationDefinition/pathology-document", token, null, null, 200, "operation")
                instanceof OperationDefinition, "Incorrect discovery resource");
        request("Patient?identifier:missing=true", token, null, null, 400, "unsupported-search");

        Patient input = new Patient();
        input.addIdentifier().setSystem("urn:one").setValue("00JavaA");
        input.addIdentifier().setSystem("urn:two").setValue("00JavaB");
        input.addName().setFamily("Independent Fixture").addGiven("Synthetic");
        input.setBirthDateElement(new DateType("1991-04-03"));
        String condition = identifierQuery("00JavaA");
        Patient created = (Patient) request("Patient", token, input, condition, 201, "patient-created");
        require(created.getIdentifier().stream().anyMatch(id -> "00JavaA".equals(id.getValue()))
                && created.getIdentifier().stream().anyMatch(id -> "00JavaB".equals(id.getValue()))
                && created.getIdentifier().size() == 3, "Missing source or laboratory identifiers");
        Patient retry = (Patient) request("Patient", token, input, condition, 200, "patient-reused");
        require(created.getId().equals(retry.getId()), "Conditional retry changed patient identity");
        request("Patient/" + created.getId(), token, null, null, 200, "patient-read");
        request("Patient/" + created.getId(), peer, null, null, 404, "peer-denial");
        request("Patient/" + created.getId(), "", null, null, 401, "anonymous-denial");
        require(((Bundle) request("Patient?" + condition, token, null, null, 200, "patient-search")).getEntry().size() == 1,
                "Exact Patient search failed");
        require(((Bundle) request("Patient?" + identifierQuery("00javaa"), token, null, null, 200, "patient-empty"))
                .getEntry().isEmpty(), "Patient search changed identifier case");
        input.getNameFirstRep().setFamily("Different Synthetic Name");
        request("Patient", token, input, condition, 409, "patient-conflict");

        ServiceRequest order = new ServiceRequest();
        order.addIdentifier().setSystem("urn:one").setValue("00JavaOrder");
        order.setSubject(new Reference("Patient/" + created.getId()));
        order.setStatus(ServiceRequest.ServiceRequestStatus.ACTIVE);
        order.setIntent(ServiceRequest.ServiceRequestIntent.ORDER);
        order.setCode(new CodeableConcept().setText("Synthetic pathology examination"));
        var authored = "2025-01-03T11:12:13.123+01:00";
        order.setAuthoredOnElement(new DateTimeType(authored));
        order.addNote().setText("Synthetic referral note");
        String orderQuery = identifierQuery("00JavaOrder");
        ServiceRequest imported = (ServiceRequest) request("ServiceRequest", token, order, orderQuery, 201, "order-created");
        ServiceRequest reused = (ServiceRequest) request("ServiceRequest", token, order, orderQuery, 200, "order-reused");
        ServiceRequest read = (ServiceRequest) request("ServiceRequest/" + imported.getId(), token, null, null, 200, "order-read");
        require(imported.getId().equals(reused.getId()) && imported.equalsDeep(read)
                && authored.equals(read.getAuthoredOnElement().getValueAsString())
                && order.getSubject().equalsDeep(read.getSubject()), "Request identity, content or offset changed");
        require(((Bundle) request("ServiceRequest?" + orderQuery, token, null, null, 200, "order-search")).getEntry().size() == 1,
                "Expected populated ServiceRequest search");
        require(((Bundle) request("ServiceRequest?" + identifierQuery("00Absent"), token, null, null, 200, "order-empty"))
                .getEntry().isEmpty(), "Expected empty ServiceRequest search");

        DiagnosticReport summary = (DiagnosticReport) request("DiagnosticReport/" + report, token, null, null, 200, "report-read");
        require(summary.getId().equals(report) && summary.getSubject().getReference().equals("Patient/" + existingPatient)
                && "final".equals(summary.getStatus().toCode()), "Issued summary identity or status differs");
        Bundle page = (Bundle) request("DiagnosticReport?patient=" + existingPatient, token, null, null, 200, "report-search");
        require(page.getEntry().size() == 1 && summary.equalsDeep(page.getEntryFirstRep().getResource()), "Report search membership differs");
        require(((Bundle) request("DiagnosticReport?patient=" + created.getId(), token, null, null, 200, "report-empty"))
                .getEntry().isEmpty(), "Report appeared under another patient");
        Bundle document = (Bundle) request("DiagnosticReport/" + report + "/$document", token, null, null, 200, "document");
        require(document.getType() == Bundle.BundleType.DOCUMENT && document.getEntryFirstRep().getResource() instanceof Composition
                && document.getIdentifier().hasValue(), "Invalid document identity or Composition");
        Set<String> references = new HashSet<>();
        Set<String> types = new HashSet<>();
        for (var entry : document.getEntry()) {
            require(references.add(entry.getFullUrl()), "Duplicate fullUrl");
            types.add(entry.getResource().fhirType());
        }
        require(types.containsAll(List.of("Patient", "DiagnosticReport", "Specimen", "Observation", "Practitioner",
                "Provenance", "ServiceRequest")), "Expected document resources missing");
        for (var entry : document.getEntry()) verifyReferences(entry.getResource(), references);
        Bundle parsedAgain = (Bundle) parser.parse(Files.readAllBytes(fixtures.resolve("document.json")));
        require(document.equalsDeep(parsedAgain), "Saved document differs from the received graph");
    }

    private static void verifyReferences(Base element, Set<String> references) {
        if (element instanceof Reference reference && reference.hasReference()
                && reference.getReference().startsWith("urn:uuid:")) {
            require(references.contains(reference.getReference()), "Unresolved local document reference");
        }
        for (Property child : element.children()) {
            for (Base value : child.getValues()) verifyReferences(value, references);
        }
    }

    void verifyPages(String token, String peer, String patient, Set<String> expected) throws Exception {
        Set<String> seen = new HashSet<>();
        String next = "DiagnosticReport?patient=" + patient + "&_count=5";
        int pages = 0;
        do {
            require(++pages <= 3, "Search exceeded expected page count");
            Bundle page = (Bundle) request(next, token, null, null, 200, "page-" + pages);
            require(page.getEntry().size() <= 5, "Search exceeded requested page size");
            for (var entry : page.getEntry()) {
                DiagnosticReport report = (DiagnosticReport) entry.getResource();
                require(expected.contains(report.getId()) && seen.add(report.getId())
                        && ("Patient/" + patient).equals(report.getSubject().getReference()), "Unexpected report on page");
            }
            next = page.getLink().stream().filter(link -> "next".equals(link.getRelation()))
                    .map(Bundle.BundleLinkComponent::getUrl).findFirst().orElse(null);
            if (pages == 1) {
                require(next != null, "Missing continuation");
                request(next, peer, null, null, 400, "peer-cursor-denial");
            }
        } while (next != null);
        require(seen.equals(expected), "Search did not return every authorized report");
    }

    public static void main(String[] args) {
        try {
            BufferedReader secrets = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            String token = secrets.readLine();
            String peer = secrets.readLine();
            var client = new VerifyFhirR4(URI.create(args[0]), Path.of(args[1]));
            if ("pages".equals(args[2])) {
                client.verifyPages(token, peer, args[3], Set.of(args[4].split(",")));
                System.out.println("Independent HL7 Java R4 pagination and cursor isolation passed");
            } else {
                client.verify(token, peer, args[2], args[3]);
                System.out.println("Independent HL7 Java R4 HTTP exchange and document consumption passed");
            }
        } catch (Exception failure) {
            // Third-party parser messages may quote the received payload.
            if (failure instanceof VerificationFailure) System.err.println(failure.getMessage());
            else System.err.println("Independent verification failed: " + failure.getClass().getSimpleName());
            System.exit(1);
        }
    }
}
