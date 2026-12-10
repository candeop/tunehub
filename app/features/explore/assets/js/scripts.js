// The whole file is inert outside /explore: the asset registry serves it on
// every page, so each entry point checks for the search form first.
function on_explore_page() {
    return document.getElementById('filters') !== null;
}

let inFlightController = null;

function field_value(id) {
    const field = document.getElementById(id);
    return field ? field.value : '';
}

function read_tags() {
    return field_value('tags')
        .split(',')
        .map(tag => tag.trim())
        .filter(tag => tag.length > 0);
}

function build_search_criteria() {
    const sorting = document.querySelector('[name="sorting"]:checked');
    return {
        csrf_token: field_value('csrf_token'),
        query: field_value('query'),
        publication_type: field_value('publication_type'),
        sorting: sorting ? sorting.value : 'newest',
        author: field_value('author'),
        tags: read_tags(),
        date_from: field_value('date_from'),
        date_to: field_value('date_to'),
        min_models: field_value('min_models'),
        max_models: field_value('max_models'),
        min_features: field_value('min_features'),
        max_features: field_value('max_features'),
    };
}

function sync_url(criteria) {
    const params = new URLSearchParams();

    if (criteria.query.trim()) params.set('query', criteria.query);
    if (criteria.publication_type !== 'any') params.set('publication_type', criteria.publication_type);
    if (criteria.sorting !== 'newest') params.set('sorting', criteria.sorting);
    if (criteria.author.trim()) params.set('author', criteria.author);
    if (criteria.tags.length) params.set('tags', criteria.tags.join(','));
    if (criteria.date_from) params.set('date_from', criteria.date_from);
    if (criteria.date_to) params.set('date_to', criteria.date_to);
    if (criteria.min_models) params.set('min_models', criteria.min_models);
    if (criteria.max_models) params.set('max_models', criteria.max_models);
    if (criteria.min_features) params.set('min_features', criteria.min_features);
    if (criteria.max_features) params.set('max_features', criteria.max_features);

    const queryString = params.toString();
    const url = queryString ? `${window.location.pathname}?${queryString}` : window.location.pathname;
    window.history.replaceState({}, '', url);
}

function apply_url_to_form() {
    const params = new URLSearchParams(window.location.search);

    document.getElementById('query').value = params.get('query') || '';
    document.getElementById('author').value = params.get('author') || '';
    document.getElementById('tags').value = params.get('tags') || '';
    document.getElementById('date_from').value = params.get('date_from') || '';
    document.getElementById('date_to').value = params.get('date_to') || '';
    document.getElementById('min_models').value = params.get('min_models') || '';
    document.getElementById('max_models').value = params.get('max_models') || '';
    document.getElementById('min_features').value = params.get('min_features') || '';
    document.getElementById('max_features').value = params.get('max_features') || '';

    const publicationType = document.getElementById('publication_type');
    const requestedPublicationType = params.get('publication_type');
    const hasPublicationType = Array.from(publicationType.options).some(
        option => option.value === requestedPublicationType
    );
    publicationType.value = hasPublicationType ? requestedPublicationType : 'any';

    const sorting = params.get('sorting') === 'oldest' ? 'oldest' : 'newest';
    const sortingOption = document.querySelector(`[name="sorting"][value="${sorting}"]`);
    if (sortingOption) sortingOption.checked = true;
}

function search_from_form() {
    const criteria = build_search_criteria();
    sync_url(criteria);
    run_search(criteria);
}

function run_search(criteria) {
    document.getElementById('results').innerHTML = '';
    document.getElementById('results_not_found').style.display = 'none';

    if (inFlightController !== null) {
        inFlightController.abort();
    }
    const controller = new AbortController();
    inFlightController = controller;

    fetch('/explore', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify(criteria),
        signal: controller.signal,
    })
        .then(response => response.json())
        .then(data => {
            document.getElementById('results').innerHTML = '';

            const resultCount = data.length;
            const resultText = resultCount === 1 ? 'dataset' : 'datasets';
            document.getElementById('results_number').textContent = `${resultCount} ${resultText} found`;

            if (resultCount === 0) {
                document.getElementById('results_not_found').style.display = 'block';
            } else {
                document.getElementById('results_not_found').style.display = 'none';
            }

            data.forEach(dataset => {
                let card = document.createElement('div');
                card.className = 'col-12';
                card.innerHTML = `
                    <div class="card">
                        <div class="card-body">
                            <div class="d-flex align-items-center justify-content-between">
                                <h3><a href="${dataset.url}">${dataset.title}</a></h3>
                                <div>
                                    <span class="badge bg-primary" style="cursor: pointer;" onclick="set_publication_type_as_query('${dataset.publication_type}')">${dataset.publication_type}</span>
                                </div>
                            </div>
                            <p class="text-secondary">${formatDate(dataset.created_at)}</p>

                            <div class="row mb-2">

                                <div class="col-md-4 col-12">
                                    <span class=" text-secondary">
                                        Description
                                    </span>
                                </div>
                                <div class="col-md-8 col-12">
                                    <p class="card-text">${dataset.description}</p>
                                </div>

                            </div>

                            <div class="row mb-2">

                                <div class="col-md-4 col-12">
                                    <span class=" text-secondary">
                                        Authors
                                    </span>
                                </div>
                                <div class="col-md-8 col-12">
                                    ${dataset.authors.map(author => `
                                        <p class="p-0 m-0">${author.name}${author.affiliation ? ` (${author.affiliation})` : ''}${author.orcid ? ` (${author.orcid})` : ''}</p>
                                    `).join('')}
                                </div>

                            </div>

                            <div class="row mb-2">

                                <div class="col-md-4 col-12">
                                    <span class=" text-secondary">
                                        Tags
                                    </span>
                                </div>
                                <div class="col-md-8 col-12">
                                    ${dataset.tags.map(tag => `<span class="badge bg-primary me-1" style="cursor: pointer;" onclick="set_tag_as_query('${tag}')">${tag}</span>`).join('')}
                                </div>

                            </div>

                            <div class="row">

                                <div class="col-md-4 col-12">

                                </div>
                                <div class="col-md-8 col-12">
                                    <a href="${dataset.url}" class="btn btn-outline-primary btn-sm" id="search" style="border-radius: 5px;">
                                        View dataset
                                    </a>
                                    <a href="/dataset/download/${dataset.id}" class="btn btn-outline-primary btn-sm" id="search" style="border-radius: 5px;">
                                        Download (${dataset.total_size_in_human_format})
                                    </a>
                                </div>


                            </div>

                        </div>
                    </div>
                `;

                document.getElementById('results').appendChild(card);
            });
        })
        .catch(error => {
            // Aborted requests are superseded queries, not failures.
            if (error.name !== 'AbortError') {
                throw error;
            }
        })
        .finally(() => {
            if (inFlightController === controller) {
                inFlightController = null;
            }
        });
}

function bind_filter_events() {
    const filters = document.querySelectorAll('#filters input, #filters select, #filters [type="radio"]');

    filters.forEach(filter => {
        // Selects and radios do not fire "input" on every browser (Chrome only
        // fires "change" for a programmatic option click), so both events run
        // the search. When a control fires both, the abort guard collapses
        // them into a single repaint.
        ['input', 'change'].forEach(eventType => filter.addEventListener(eventType, () => {
            if (filter.id === 'csrf_token') return;
            search_from_form();
        }));
    });
}

function formatDate(dateString) {
    const options = {day: 'numeric', month: 'long', year: 'numeric', hour: 'numeric', minute: 'numeric'};
    const date = new Date(dateString);
    return date.toLocaleString('en-US', options);
}

function set_tag_as_query(tagName) {
    const tagsInput = document.getElementById('tags');
    const tags = read_tags();
    const tag = tagName.trim();

    if (tag && !tags.includes(tag)) {
        tags.push(tag);
    }
    tagsInput.value = tags.join(', ');
    tagsInput.dispatchEvent(new Event('input', {bubbles: true}));
}

function set_publication_type_as_query(publicationType) {
    const publicationTypeSelect = document.getElementById('publication_type');
    for (let i = 0; i < publicationTypeSelect.options.length; i++) {
        if (publicationTypeSelect.options[i].text === publicationType.trim()) {
            // Set the value of the select to the value of the matching option
            publicationTypeSelect.value = publicationTypeSelect.options[i].value;
            break;
        }
    }
    publicationTypeSelect.dispatchEvent(new Event('input', {bubbles: true}));
}

// Guarded: the asset registry serves every feature's script on every page, so
// this file also loads where the explore form does not exist.
if (document.getElementById('clear-filters')) {
    document.getElementById('clear-filters').addEventListener('click', clearFilters);
}

function clearFilters() {
    document.getElementById('query').value = '';
    document.getElementById('publication_type').value = 'any';

    const newestOption = document.querySelector('[name="sorting"][value="newest"]');
    if (newestOption) newestOption.checked = true;

    document.getElementById('author').value = '';
    document.getElementById('tags').value = '';
    document.getElementById('date_from').value = '';
    document.getElementById('date_to').value = '';
    document.getElementById('min_models').value = '';
    document.getElementById('max_models').value = '';
    document.getElementById('min_features').value = '';
    document.getElementById('max_features').value = '';

    document.getElementById('query').dispatchEvent(new Event('input', {bubbles: true}));
}

document.addEventListener('DOMContentLoaded', () => {
    if (!on_explore_page()) return;

    apply_url_to_form();
    bind_filter_events();
    search_from_form();
});
