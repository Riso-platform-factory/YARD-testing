# shellcheck shell=bash
source "$scripts/tour-case.sh"

# A checkpoint must pass against fresh pixels before the next input is sent.
tour_checkpoint() {
    local stage=$1
    reveal_checkpoint() {
        timeout 8s import -window "$yard_window" -resize 200% "$case_dir/reveal-$stage.png"
        timeout 8s convert "$case_dir/reveal-$stage.png" -colorspace Gray -threshold 65% "$case_dir/reveal-$stage-caption.png"
        "$python" "$scripts/reveal-checks.py" "virtual-list" "$stage" "$case_dir" "$case_dir/reveal-$stage-caption.png" tesseract
    }
    wait_until 10 reveal_checkpoint
}
