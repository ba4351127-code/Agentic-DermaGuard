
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
    // 4. Upload form and save data
    // --------------------------------
    const uploadForm = document.getElementById("uploadForm");

    if (uploadForm) {
        uploadForm.addEventListener("submit", function (event) {
            event.preventDefault();

            const fileInput = document.getElementById("skinImage");
            const ageInput = document.getElementById("age");
            const sexInput = document.getElementById("sex");
            const locationInput = document.getElementById("location");
            const message = document.getElementById("uploadMessage");

            const file = fileInput.files[0];

            message.textContent = "";

            if (!file) {
                message.textContent = "Please select an image first.";
                return;
            }

            // Validate age if provided
            const age = ageInput.value.trim();

            if (age !== "" &&
                (!Number.isInteger(Number(age)) ||
                    Number(age) < 1 ||
                    Number(age) > 120)) {

                message.textContent =
                    "Please enter a valid age between 1 and 120.";
                ageInput.focus();
                return;
            }

            // Convert image into a temporary preview format
            const reader = new FileReader();

            reader.onload = function () {

                const uploadData = {
                    image: reader.result,
                    fileName: file.name,
                    age: age,
                    sex: sexInput.value,
                    lesionLocation: locationInput.value.trim()
                };

                try {
                    sessionStorage.setItem(
                        "dermaguardUpload",
                        JSON.stringify(uploadData)
                    );

                    window.location.href = "analysis.html";

                } catch (error) {
                    message.textContent =
                        "Image is too large to preview. Please select a smaller image.";
                }
            };

            reader.onerror = function () {
                message.textContent = "Unable to read the selected image.";
            };

            reader.readAsDataURL(file);
        });
    }
    // --------------------------------
    // 5. Display uploaded data on analysis page
    // --------------------------------
    const uploadedImage = document.getElementById("uploadedImage");

    if (uploadedImage) {

        const savedData = sessionStorage.getItem("dermaguardUpload");

        if (savedData) {

            const data = JSON.parse(savedData);

            // Display uploaded image
            uploadedImage.src = data.image;
            uploadedImage.style.display = "block";

            document.getElementById("imageFileName").textContent =
                data.fileName;

            // Display patient context
            document.getElementById("analysisAge").textContent =
                "Age: " + (data.age || "Not provided");

            document.getElementById("analysisSex").textContent =
                "Sex: " + (data.sex || "Not provided");

            document.getElementById("analysisLocation").textContent =
                "Lesion Location: " + (data.lesionLocation || "Not provided");
        }
    }
});
