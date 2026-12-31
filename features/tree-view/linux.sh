# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
source "$scripts/tour-case.sh"

tree_edit_atspi() {
    timeout 16s "$python" "$feature_root/tree-view/linux-atspi.py" "$@" --pid "$app_pid"
}

tree_edit_check() {
    "$python" "$feature_root/tree-view/checks.py" "$@"
}

tree_edit_wait_rows() {
    local stage=$1 selected=${2:-}
    tree_edit_check_rows() {
        local rows
        rows=$(tree_edit_atspi rows) || return 1
        if [[ -n $selected ]]; then
            tree_edit_check rows "$rows" "$stage" "$selected"
        else
            tree_edit_check rows "$rows" "$stage"
        fi
    }
    wait_until 10 tree_edit_check_rows
}

tree_edit_wait_selected() {
    local name=$1
    tree_edit_check_selected() {
        local rows
        rows=$(tree_edit_atspi rows) || return 1
        tree_edit_check selected "$rows" "$name"
    }
    wait_until 8 tree_edit_check_selected
}

tree_edit_case() {
    local after
    export "$tour_variable=$(tour_spec value)"
    start_app
    trace "$(tour_spec init)"
    card initial "$(tour_spec title)"

    # Wait for "Projects" to finish loading its initial four children.
    tree_edit_wait_rows loaded

    # Five edits: five more rows and one tree-edit group with edits=5.
    after=$(tree_edit_check trace-count "$case_dir/home")
    click "Five edits"
    tree_edit_wait_rows five-edits
    wait_until 8 tree_edit_check trace-edit "$case_dir/home" "$after" 5

    # Choose Engineering, rename it, then move it up.
    tree_edit_atspi click-row --name Engineering >/dev/null
    tree_edit_wait_selected Engineering

    after=$(tree_edit_check trace-count "$case_dir/home")
    click "Rename"
    tree_edit_wait_rows renamed "Renamed project 19"
    wait_until 8 tree_edit_check trace-edit "$case_dir/home" "$after" 1

    after=$(tree_edit_check trace-count "$case_dir/home")
    click "Move up"
    tree_edit_wait_rows moved "Renamed project 19"
    wait_until 8 tree_edit_check trace-edit "$case_dir/home" "$after" 1

    # Remove the renamed project.
    after=$(tree_edit_check trace-count "$case_dir/home")
    click "Remove"
    tree_edit_wait_rows removed
    wait_until 8 tree_edit_check trace-edit "$case_dir/home" "$after" 1

    # Refresh replaces the roots while keeping Projects open with its edited children.
    after=$(tree_edit_check trace-count "$case_dir/home")
    click "Refresh"
    wait_until 8 tree_edit_check trace-refresh "$case_dir/home" "$after"
    tree_edit_wait_rows refreshed

    shot final
    tree_edit_check privacy "$case_dir/home"
    tour_spec privacy --home "$case_dir/home"
}

# A checkpoint must pass against fresh pixels before the next input is sent.
tour_checkpoint() {
    local stage=$1
    reveal_checkpoint() {
        timeout 8s import -window "$yard_window" -resize 200% "$case_dir/reveal-$stage.png"
        timeout 8s convert "$case_dir/reveal-$stage.png" -colorspace Gray -threshold 65% "$case_dir/reveal-$stage-caption.png"
        "$python" "$scripts/reveal-checks.py" "tree-view" "$stage" "$case_dir" "$case_dir/reveal-$stage-caption.png" tesseract
    }
    wait_until 10 reveal_checkpoint
}

prepare_case() {
    if [[ $case_name == tree-view-edit ]]; then
        run_case "$case_name" tree_edit_case
    else
        run_case "$case_name" tour_case
    fi
}
