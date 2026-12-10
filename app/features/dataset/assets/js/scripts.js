var currentId = 0;
        var amount_authors = 0;

        function show_upload_dataset() {
            document.getElementById("upload_dataset").style.display = "block";
        }

        function generateIncrementalId() {
            return currentId++;
        }

        function addField(newAuthor, name, text, className = 'col-lg-6 col-12 mb-3') {
            let fieldWrapper = document.createElement('div');
            fieldWrapper.className = className;

            let label = document.createElement('label');
            label.className = 'form-label';
            label.for = name;
            label.textContent = text;

            let field = document.createElement('input');
            field.name = name;
            field.className = 'form-control';

            fieldWrapper.appendChild(label);
            fieldWrapper.appendChild(field);
            newAuthor.appendChild(fieldWrapper);
        }

        function addRemoveButton(newAuthor) {
            let buttonWrapper = document.createElement('div');
            buttonWrapper.className = 'col-12 mb-2';

            let button = document.createElement('button');
            button.textContent = 'Remove author';
            button.className = 'btn btn-danger btn-sm';
            button.type = 'button';
            button.addEventListener('click', function (event) {
                event.preventDefault();
                newAuthor.remove();
            });

            buttonWrapper.appendChild(button);
            newAuthor.appendChild(buttonWrapper);
        }

        function createAuthorBlock(idx, suffix) {
            let newAuthor = document.createElement('div');
            newAuthor.className = 'author row';
            newAuthor.style.cssText = "border:2px dotted #ccc;border-radius:10px;padding:10px;margin:10px 0; background-color: white";

            addField(newAuthor, `${suffix}authors-${idx}-name`, 'Name *');
            addField(newAuthor, `${suffix}authors-${idx}-affiliation`, 'Affiliation');
            addField(newAuthor, `${suffix}authors-${idx}-orcid`, 'ORCID');
            addRemoveButton(newAuthor);

            return newAuthor;
        }

        function check_title_and_description() {
            let titleInput = document.querySelector('input[name="title"]');
            let descriptionTextarea = document.querySelector('textarea[name="desc"]');

            titleInput.classList.remove("error");
            descriptionTextarea.classList.remove("error");
            clean_upload_errors();

            let titleLength = titleInput.value.trim().length;
            let descriptionLength = descriptionTextarea.value.trim().length;

            if (titleLength < 3) {
                write_upload_error("Title must contain at least 3 characters.");
                titleInput.classList.add("error");
            }

            if (descriptionLength < 3) {
                write_upload_error("Description must contain at least 3 characters.");
                descriptionTextarea.classList.add("error");
            }

            return (titleLength >= 3 && descriptionLength >= 3);
        }


        // Guarded: the asset registry serves this file on every page, and the
        // upload form only exists on /dataset/upload.
        if (document.getElementById('add_author')) {
            document.getElementById('add_author').addEventListener('click', function () {
                let authors = document.getElementById('authors');
                let newAuthor = createAuthorBlock(amount_authors++, "");
                authors.appendChild(newAuthor);
            });
        }


        document.addEventListener('click', function (event) {
            if (event.target && (
                event.target.classList.contains('add_author_to_uvl') ||
                event.target.classList.contains('add_author_to_musicxml')
            )) {
                let isMusicxml = event.target.classList.contains('add_author_to_musicxml');
                let authorsButtonId = event.target.id;
                let authorsId = authorsButtonId.replace("_button", "");
                let authors = document.getElementById(authorsId);
                let id = authorsId.replace("_form_authors", "");
                let prefix = isMusicxml ? `musicxml_scores-${id}-` : `feature_models-${id}-`;
                let newAuthor = createAuthorBlock(amount_authors, prefix);
                authors.appendChild(newAuthor);
            }
        });

        function show_loading() {
            window.datasetPublishing = true;
            document.getElementById("upload_button").style.display = "none";
            document.getElementById("loading").style.display = "block";
            if (window.syncDatasetUpload) window.syncDatasetUpload();
        }

        function hide_loading() {
            window.datasetPublishing = false;
            document.getElementById("upload_button").style.display = "block";
            document.getElementById("loading").style.display = "none";
            if (window.syncDatasetUpload) window.syncDatasetUpload();
        }

        function clean_upload_errors() {
            document.getElementById("upload_error_messages").replaceChildren();
            document.getElementById("upload_error").style.display = 'none';
        }

        function write_upload_error(error_message) {
            const alert = document.createElement('p');
            alert.textContent = error_message;
            document.getElementById("upload_error_messages").appendChild(alert);
            document.getElementById("upload_error").style.display = 'block';
        }

        window.addEventListener('load', function () {
            const uploadButton = document.getElementById('upload_button');
            if (!uploadButton) return;

            const checkbox = document.getElementById('agreeCheckbox');
            checkbox.addEventListener('change', function () {
                if (window.syncDatasetUpload) window.syncDatasetUpload();
            });
            if (window.syncDatasetUpload) window.syncDatasetUpload();
            test_zenodo_connection();

            uploadButton.addEventListener('click', async function () {
                if (!window.canPublishDataset || !window.canPublishDataset()) return;
                clean_upload_errors();
                if (!check_title_and_description()) return;

                const formData = {};
                ["basic_info_form", "uploaded_models_form"].forEach((formId) => {
                    const form = document.getElementById(formId);
                    form.querySelectorAll('input, select, textarea').forEach(input => {
                        if (input.name) {
                            formData[input.name] = formData[input.name] || [];
                            formData[input.name].push(input.value);
                        }
                    });
                });

                // Preserve the existing form encoding, including the locked dataset type.
                const formUploadData = new FormData();
                formUploadData.append('csrf_token', document.getElementById('csrf_token').value);
                for (const key of Object.keys(formData)) {
                    formUploadData.set(key, formData[key]);
                }

                if (Array.isArray(formData.author_orcid)) {
                    for (const value of formData.author_orcid) {
                        const orcid = value.trim();
                        if (orcid !== '' && !isValidOrcid(orcid)) {
                            write_upload_error('ORCID value does not conform to valid format: ' + orcid);
                            return;
                        }
                    }
                }
                if (Array.isArray(formData.author_name) && formData.author_name.some(name => !name.trim())) {
                    write_upload_error("The author's name cannot be empty");
                    return;
                }

                show_loading();
                try {
                    const response = await fetch('/dataset/upload', {
                        method: 'POST',
                        body: formUploadData
                    });
                    if (response.redirected) throw new Error('Unexpected redirect');
                    if (response.ok) {
                        window.location.href = '/dataset/list';
                        return;
                    }
                    const data = await response.json();
                    const message = typeof data.message === 'string'
                        ? data.message : JSON.stringify(data.message);
                    write_upload_error(message || 'The server rejected the dataset.');
                } catch (error) {
                    write_upload_error('Publication could not be confirmed. Check My datasets before retrying.');
                }
                hide_loading();
            });
        });


        function isValidOrcid(orcid) {
            let orcidRegex = /^\d{4}-\d{4}-\d{4}-\d{4}$/;
            return orcidRegex.test(orcid);
        }