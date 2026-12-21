
document.addEventListener("DOMContentLoaded", () => {

    // --------------------------------
    // 1. Scroll reveal animation
    // --------------------------------
    const revealElements = document.querySelectorAll(".reveal");

    if ("IntersectionObserver" in window) {
        const observer = new IntersectionObserver((entries, observer) => {
            entries.forEach((entry) => {
                if (entry.isIntersecting) {
                    entry.target.classList.add("visible");
                    observer.unobserve(entry.target);
                }
            });
        }, {
            threshold: 0.12
        });

        revealElements.forEach((element) => {
            observer.observe(element);
        });
    } else {
        revealElements.forEach((element) => {
            element.classList.add("visible");
        });
    }


    // --------------------------------
    // 2. Mobile navigation
    // --------------------------------
    const menuToggle = document.getElementById("menuToggle");
    const navLinks = document.getElementById("navLinks");

    if (menuToggle && navLinks) {
        menuToggle.addEventListener("click", () => {
            const isOpen = navLinks.classList.toggle("active");

            menuToggle.textContent = isOpen ? "✕" : "☰";
            menuToggle.setAttribute("aria-expanded", String(isOpen));
        });

        navLinks.querySelectorAll("a").forEach((link) => {
            link.addEventListener("click", () => {
                navLinks.classList.remove("active");
                menuToggle.textContent = "☰";
                menuToggle.setAttribute("aria-expanded", "false");
            });
        });
    }


    // --------------------------------
    // 3. Image upload and preview
    // --------------------------------
    const skinImage = document.getElementById("skinImage");
    const preview = document.getElementById("imagePreview");
    const container = document.getElementById("previewContainer");
    const fileName = document.getElementById("fileName");

    let previewUrl = null;

    if (skinImage) {
        skinImage.addEventListener("change", function () {
            const file = this.files[0];

            if (!file) return;

            const allowedTypes = ["image/jpeg", "image/png"];

            if (!allowedTypes.includes(file.type)) {
                alert("Please select a JPG, JPEG or PNG image.");
                this.value = "";
                clearPreview();
                return;
            }

            if (file.size === 0) {
                alert("The selected image is empty.");
                this.value = "";
                clearPreview();
                return;
            }

            if (previewUrl) {
                URL.revokeObjectURL(previewUrl);
            }

            previewUrl = URL.createObjectURL(file);

            if (preview && container && fileName) {
                preview.src = previewUrl;
                fileName.textContent = file.name;
                container.style.display = "block";
            }
        });
    }

    function clearPreview() {
        if (previewUrl) {
            URL.revokeObjectURL(previewUrl);
            previewUrl = null;
        }

        if (preview) preview.removeAttribute("src");
        if (fileName) fileName.textContent = "";
        if (container) container.style.display = "none";
    }

    // --------------------------------
    // 4. Upload image to FastAPI backend
    // --------------------------------

    const uploadForm = document.getElementById("uploadForm");

    const API_BASE_URL = "http://127.0.0.1:8001";

    if (uploadForm) {
        uploadForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            const fileInput = document.getElementById("skinImage");
            const ageInput = document.getElementById("age");
            const sexInput = document.getElementById("sex");
            const locationInput = document.getElementById("location");
            const message = document.getElementById("uploadMessage");
            const submitButton = uploadForm.querySelector(
                'button[type="submit"]'
            );

            const file = fileInput.files[0];

            message.textContent = "";

            if (!file) {
                message.textContent = "Please select an image first.";
                return;
            }

            const age = ageInput.value.trim();

            if (
                age !== "" &&
                (!Number.isInteger(Number(age)) ||
                    Number(age) < 1 ||
                    Number(age) > 120)
            ) {
                message.textContent =
                    "Please enter a valid age between 1 and 120.";
                ageInput.focus();
                return;
            }

            const formData = new FormData();

            formData.append("image", file);

            if (age !== "") {
                formData.append("age", age);
            }

            if (sexInput.value !== "") {
                formData.append("sex", sexInput.value);
            }

            const lesionLocation = locationInput.value.trim();

            if (lesionLocation !== "") {
                formData.append("lesion_location", lesionLocation);
            }

            try {
                submitButton.disabled = true;
                message.textContent = "Connecting to DermaGuard AI...";

                const response = await fetch(
                    `${API_BASE_URL}/predict`,
                    {
                        method: "POST",
                        body: formData
                    }
                );

                let result;

                try {
                    result = await response.json();
                } catch {
                    throw new Error(
                        `Server returned an invalid response (${response.status}).`
                    );
                }

                // Handle HTTP errors separately from screening decisions
                if (!response.ok) {
                    const detail = typeof result.detail === "string"
                        ? result.detail
                        : `Request failed with HTTP ${response.status}.`;

                    throw new Error(detail);
                }

                // Save uploaded image for analysis page
                const reader = new FileReader();

                reader.onload = function () {
                    try {
                        const uploadData = {
                            image: reader.result,
                            fileName: file.name,
                            age: age,
                            sex: sexInput.value,
                            lesionLocation: lesionLocation
                        };

                        sessionStorage.setItem(
                            "dermaguardUpload",
                            JSON.stringify(uploadData)
                        );

                        sessionStorage.setItem(
                            "dermaguardResult",
                            JSON.stringify(result)
                        );

                        window.location.href = "analysis.html";

                    } catch (error) {
                        console.error(error);
                        message.textContent =
                            "Unable to save results. Please try a smaller image.";
                        submitButton.disabled = false;
                    }
                };

                reader.onerror = function () {
                    message.textContent =
                        "Unable to read the uploaded image.";
                    submitButton.disabled = false;
                };

                reader.readAsDataURL(file);

            } catch (error) {
                console.error("DermaGuard API Error:", error);

                message.textContent =
                    "Screening service error: " + error.message;

                submitButton.disabled = false;
            }
        });
    }
    // --------------------------------
    // 5. Display uploaded data and backend results
    // --------------------------------

    const uploadedImage = document.getElementById("uploadedImage");

    if (uploadedImage) {
        try {
            const savedData = sessionStorage.getItem("dermaguardUpload");
            const savedResult = sessionStorage.getItem("dermaguardResult");

            if (savedData) {
                const data = JSON.parse(savedData);

                uploadedImage.src = data.image;
                uploadedImage.style.display = "block";

                document.getElementById("imageFileName").textContent =
                    data.fileName || "";

                document.getElementById("analysisAge").textContent =
                    "Age: " + (data.age || "Not provided");

                document.getElementById("analysisSex").textContent =
                    "Sex: " + (data.sex || "Not provided");

                document.getElementById("analysisLocation").textContent =
                    "Lesion Location: " +
                    (data.lesionLocation || "Not provided");
            }

            if (!savedResult) {
                throw new Error("No backend result was found.");
            }

            const result = JSON.parse(savedResult);

            const heading = document.getElementById("resultTitle");
            const description = document.getElementById("resultDescription");
            const decision = document.getElementById("decisionValue");
            const prediction = document.getElementById("predictionValue");
            const confidence = document.getElementById("confidenceValue");

            // Display decision
            decision.textContent = result.decision || "Decision unavailable";

            if (result.decision === "REFER") {
                heading.textContent = "Screening Review Recommended";
                description.textContent =
                    "The multi-agent pipeline completed. The screening result recommends professional review.";

            } else if (result.decision === "RE_IMAGE") {
                heading.textContent = "New Image Required";
                description.textContent =
                    "The image quality requirements were not met. Please upload a clearer image.";

            } else if (result.decision === "INVALID_INPUT") {
                heading.textContent = "Invalid Input";
                description.textContent =
                    "Input validation failed. Please check the uploaded image.";

            } else {
                heading.textContent = "Screening Result Received";
                description.textContent =
                    "The backend returned a screening response.";
            }
            if (result.prediction) {
                prediction.textContent =
                    "Model output class (not a diagnosis): " + result.prediction;
            } else {
                prediction.textContent = "Model output class: Unavailable";
            }

            if (typeof result.confidence === "number") {
                confidence.textContent =
                    "Model confidence: " +
                    (result.confidence * 100).toFixed(2) + "%";
            } else {
                confidence.textContent = "Model confidence: Unavailable";
            }

            // --------------------------------
            // DISPLAY REAL AGENT STATUS
            // --------------------------------

            const agents = result.agents || {};

            // DISPLAY ACTUAL AGENT OUTPUTS

            const agentResultsContainer = document.getElementById("agentResults");

            if (agentResultsContainer) {
                agentResultsContainer.innerHTML = "";

                const agentNames = {
                    A0: "Input Validation Agent",
                    A1: "Image Quality Agent",
                    A2: "Diagnosis Agent",
                    A3: "Lesion Analysis Agent",
                    A4: "Patient Context Agent",
                    A5: "Safety Review Agent",
                    A6: "Coordinator Agent"
                };

                Object.entries(agentNames).forEach(([agentId, agentName]) => {
                    const output = agents[agentId];

                    const card = document.createElement("div");
                    card.className = "agent-result-card";

                    const heading = document.createElement("h4");
                    heading.textContent = `${agentId} - ${agentName}`;

                    const details = document.createElement("pre");
                    details.textContent = output
                        ? JSON.stringify(output, null, 2)
                        : "Not executed for this request.";

                    card.appendChild(heading);
                    card.appendChild(details);

                    agentResultsContainer.appendChild(card);
                });
            }


            const agentNames = {
                A0: "Input Validation",
                A1: "Image Quality",
                A2: "AI Model Analysis",
                A3: "Lesion Analysis",
                A4: "Patient Context",
                A5: "Safety Review",
                A6: "Final Coordination"
            };

            Object.entries(agentNames).forEach(([agentId, name]) => {

                const node = document.querySelector(
                    `.workflow-node[data-agent="${agentId}"]`
                );

                if (!node) return;

                const statusElement = node.querySelector(".workflow-status");
                const output = agents[agentId];

                let status = "Not Executed";

                if (output) {

                    status = "Output Received";

                    if (agentId === "A0") {
                        status = output.valid === true
                            ? "Validated"
                            : output.valid === false
                                ? "Invalid Input"
                                : output.status || "Output Received";
                    }

                    else if (agentId === "A1") {
                        status = output.quality_status === "PASS"
                            ? "Quality Passed"
                            : output.quality_status || "Output Received";
                    }

                    else if (agentId === "A2") {
                        status = "Model Output Received";
                    }

                    else if (agentId === "A3") {
                        status = "Analysis Completed";
                    }

                    else if (agentId === "A4") {
                        status = output.status || "Context Evaluated";
                    }

                    else if (agentId === "A5") {
                        status =
                            output.safety_flag || output.veto_auto_triage
                                ? "Safety Review Required"
                                : "Safety Output Received";
                    }

                    else if (agentId === "A6") {
                        status = "Decision Coordinated";
                    }
                }

                statusElement.textContent = status;
            });
            // --------------------------------
            // FINAL WORKFLOW DECISION
            // --------------------------------
            const finalStatus = document.getElementById(
                "finalWorkflowStatus"
            );

            if (finalStatus) {
                finalStatus.textContent =
                    result.decision || "Decision Unavailable";
            }
            // --------------------------------
            // EXCEPTION BRANCHES
            // --------------------------------
            const invalidBranch = document.getElementById(
                "invalidInputBranch"
            );
            const reimageBranch = document.getElementById(
                "reimageBranch"
            );
            if (invalidBranch) {
                invalidBranch.style.display =
                    result.decision === "INVALID_INPUT" ? "block" : "none";
            }
            if (reimageBranch) {
                reimageBranch.style.display =
                    result.decision === "RE_IMAGE" ? "block" : "none";
            }
            // --------------------------------
            // DISPLAY SCREENING RATIONALE
            // --------------------------------
            const rationaleList = document.getElementById("rationaleList");
            if (rationaleList) {

                rationaleList.innerHTML = "";

                const rationale = Array.isArray(result.rationale)
                    ? result.rationale
                    : result.rationale
                        ? [result.rationale]
                        : [];

                if (rationale.length > 0) {

                    rationale.forEach(reason => {
                        const item = document.createElement("li");
                        item.textContent = String(reason);
                        rationaleList.appendChild(item);
                    });

                } else {

                    rationaleList.textContent =
                        "No additional rationale was provided.";
                }
            }
        } catch (error) {
            console.error("Analysis display error:", error);

            const heading = document.getElementById("resultTitle");
            const description = document.getElementById("resultDescription");

            if (heading) heading.textContent = "Result Unavailable";

            if (description) {
                description.textContent =
                    "Unable to display the backend result. Please upload the image again.";
            }
        }
    }
});
