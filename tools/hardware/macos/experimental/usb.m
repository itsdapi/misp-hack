// Native macOS interface for the BR28 bulk transport. Single session per process.
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <IOUSBHost/IOUSBHost.h>

static IOUSBHostDevice *device;
static IOUSBHostInterface *interface;
static IOUSBHostPipe *pipes[2];

static int fail(const char *step, NSError *error) {
    fprintf(stderr, "%s: %s\n", step, error ? error.description.UTF8String : "USB service unavailable");
    return -1;
}

void br_close(void) {
    @autoreleasepool {
        pipes[0] = pipes[1] = nil;
        [interface destroy];
        interface = nil;
        [device destroy];
        device = nil;
    }
}

int br_open(int config, int number, int input, int output) {
    @autoreleasepool {
        NSError *err = nil;
        NSMutableDictionary *match = CFBridgingRelease(IOServiceMatching("IOUSBHostDevice"));
        match[@"idVendor"] = @(0x4c4a);
        match[@"idProduct"] = @(0x3442);
        io_iterator_t iter;
        if (IOServiceGetMatchingServices(kIOMainPortDefault, CFBridgingRetain(match), &iter))
            return fail("enumerate",nil);
        io_service_t service = IOIteratorNext(iter), other = IOIteratorNext(iter);
        IOObjectRelease(iter);
        if (!service || other) {
            if (service) IOObjectRelease(service);
            if (other) IOObjectRelease(other);
            return fail("expected one BR28",nil);
        }
        device = [[IOUSBHostDevice alloc] initWithIOService:service
            options:IOUSBHostObjectInitOptionsDeviceCapture queue:nil error:&err interestHandler:nil];
        IOObjectRelease(service);
        if (!device) return fail("capture",err);
        if (![device configureWithValue:config matchInterfaces:NO error:&err])
            return fail("configure",err);
        for (int attempt=0; attempt<30 && !interface; attempt++) {
            if (IORegistryEntryGetChildIterator(device.ioService,kIOServicePlane,&iter))
                return fail("interfaces",nil);
            while ((service = IOIteratorNext(iter))) {
                NSNumber *n = CFBridgingRelease(IORegistryEntryCreateCFProperty(service,
                    CFSTR("bInterfaceNumber"),kCFAllocatorDefault,0));
                if (n && n.intValue == number && IOObjectConformsTo(service,"IOUSBHostInterface")) {
                    interface = [[IOUSBHostInterface alloc] initWithIOService:service options:0
                        queue:nil error:&err interestHandler:nil];
                }
                IOObjectRelease(service);
                if (interface) break;
            }
            IOObjectRelease(iter);
            if (!interface) [NSThread sleepForTimeInterval:0.03];
        }
        if (!interface) return fail("open interface",err);
        pipes[0] = [interface copyPipeWithAddress:output error:&err];
        pipes[1] = [interface copyPipeWithAddress:input error:&err];
        return pipes[0] && pipes[1] ? 0 : fail("bulk pipes",err);
    }
}

int br_transfer(int incoming, void *buffer, int size, int timeout) {
    @autoreleasepool {
        NSError *err = nil;
        NSUInteger count = 0;
        NSMutableData *data = [NSMutableData dataWithLength:size];
        if (!incoming) memcpy(data.mutableBytes,buffer,size);
        if (![pipes[incoming] sendIORequestWithData:data bytesTransferred:&count
            completionTimeout:timeout/1000.0 error:&err] || count > size)
            return fail("bulk transfer",err);
        if (incoming) memcpy(buffer,data.bytes,count);
        return (int)count;
    }
}
