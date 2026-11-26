# shellcheck shell=bash
# Fill in the case actions and assertions. The frame supplies the case name and tour variable.
# shellcheck disable=SC2154,SC2329
example_case() {
    export "$tour_variable=$case_name"
    start_app
    printf 'Add behavior and evidence checks here.\n' >&2
    return 1
}

prepare_case() {
    run_case "$case_name" example_case
}
