fn main() {
    println!("cargo:rerun-if-changed=src/popup.c");
    cc::Build::new().file("src/popup.c").compile("popup");
    for library in ["X11", "Xrandr", "Xext", "pangocairo-1.0"] {
        println!("cargo:rustc-link-lib={library}");
    }
}
